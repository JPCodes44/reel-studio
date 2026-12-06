"""Text bent through a lens, as an image the export lays over the video. A port of src/fisheyetext.cpp."""

from __future__ import annotations

import math

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

from .. import constants as C
from ..model import Text
from . import fonts
from .util import qround

W, H = C.WIDTH, C.HEIGHT
PADDING = 1.45
MAX_BULGE = 0.6
SHADOW_X, SHADOW_Y = 0.66, 1.0
SHADOW_BLUR = 5
BOX_PADDING = 18
BOX_RADIUS = 12
FLAT_SCALE = 4
LENS_SCALE = 2
MAX_FLAT_PIXELS = 64_000_000  # the supersampled flat text; past this the text is too big to bend
STRIP_ROWS = 64  # output rows bent at a time, to keep the working arrays small
BLUR_REACH = 2 * SHADOW_BLUR + 2  # how far the two shadow blurs carry, with a little to spare


class FisheyeError(ValueError):
    """The text can't be bent (too large)."""


def _draw_line(draw, xy, line, font, spacing, color, stroke, stroke_color) -> None:
    kw = {"stroke_width": stroke, "stroke_fill": stroke_color} if stroke > 0 else {}
    if spacing == 0:
        draw.text(xy, line, font=font, fill=color, **kw)
        return
    x, y = xy
    for ch in line:
        draw.text((x, y), ch, font=font, fill=color, **kw)
        x += font.getlength(ch) + spacing


def _bilinear(img: np.ndarray, fx: np.ndarray, fy: np.ndarray, premultiply: bool = False,
              origin: tuple[int, int] = (0, 0), full: tuple[int, int] | None = None) -> np.ndarray:
    """Samples img at (fx, fy); outside it reads transparent. img may be a piece of a bigger (full = (w, h))
    image whose top-left sits at origin; it must hold every in-bounds pixel the samples touch. With
    premultiply, img is straight RGBA and each sample is premultiplied as it is read."""
    ch, cw = img.shape[:2]
    w, h = full if full else (cw, ch)
    ox, oy = origin
    x0, y0 = np.floor(fx).astype(np.int64), np.floor(fy).astype(np.int64)
    tx, ty = (fx - x0)[..., None], (fy - y0)[..., None]

    def at(yy, xx):
        valid = (xx >= 0) & (yy >= 0) & (xx < w) & (yy < h)
        v = img[np.clip(yy - oy, 0, ch - 1), np.clip(xx - ox, 0, cw - 1)]
        if premultiply:
            v = v.astype(np.float32)
            v[..., :3] *= v[..., 3:4] / 255.0
        return v * valid[..., None]

    return (at(y0, x0) * (1 - tx) * (1 - ty) + at(y0, x0 + 1) * tx * (1 - ty)
            + at(y0 + 1, x0) * (1 - tx) * ty + at(y0 + 1, x0 + 1) * tx * ty)


def _paste(frame: Image.Image, img: Image.Image, x: int, y: int) -> Image.Image:
    layer = Image.new("RGBA", frame.size, (0, 0, 0, 0))
    layer.paste(img, (x, y))
    return Image.alpha_composite(frame, layer)


def render(text: Text) -> Image.Image:
    frame = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    if not text.text.strip():
        return frame
    size = min(max(text.size, 1), 1000)
    font = fonts.load(text.font_of(), text.bold_of(), text.italic, size)
    spacing = text.spacing_of()
    lines = fonts.wrap(text.text, font, round(W * 0.94), spacing)
    ascent, descent = font.getmetrics()
    line_h = ascent + descent
    block_w = math.ceil(max(fonts.text_width(font, line, spacing) for line in lines))
    block_h = line_h * len(lines)
    fill, outline, box = text.color_of("fill"), text.color_of("outline"), text.color_of("box")
    pad = BOX_PADDING if box[3] > 0 else 0
    core_w, core_h = block_w + 2 * pad, block_h + 2 * pad
    w, h = math.ceil(core_w * PADDING), math.ceil(core_h * PADDING)
    if w <= 0 or h <= 0:
        return frame
    if w * h * FLAT_SCALE * FLAT_SCALE > MAX_FLAT_PIXELS:
        words = text.text.split()
        preview = " ".join(words[:4]) + (" ..." if len(words) > 4 else "")
        raise FisheyeError(f'Fisheye text "{preview}" is too large to bend at size {size}: '
                           "make it smaller or shorter.")

    s = FLAT_SCALE
    big_font = fonts.load(text.font_of(), text.bold_of(), text.italic, size * s)
    flat = Image.new("RGBA", (w * s, h * s), (0, 0, 0, 0))
    draw = ImageDraw.Draw(flat)
    bx, by = (w - core_w) // 2, (h - core_h) // 2
    if pad:
        draw.rounded_rectangle([bx * s, by * s, (bx + core_w) * s, (by + core_h) * s], radius=BOX_RADIUS * s, fill=box)
    tx, ty = bx + pad, by + pad

    def draw_lines(stroke: float, color, stroke_color) -> None:
        for k, line in enumerate(lines):
            lw = fonts.text_width(font, line, spacing)
            lx = tx if text.align == "left" else tx + block_w - lw if text.align == "right" else tx + (block_w - lw) / 2
            _draw_line(draw, (lx * s, (ty + k * line_h) * s), line, big_font, spacing * s, color,
                       round(stroke * s), stroke_color)

    half = text.thickness / 2
    if outline[3] > 0 and text.outline_width_of() > 0:
        draw_lines(half + text.outline_width_of(), outline, outline)
    if half > 0:
        draw_lines(half, fill, fill)
    draw_lines(0, fill, None)

    left, top = qround(text.x * W - w / 2), qround(text.y * H - h / 2)
    shadow_color = text.color_of("shadow")
    shadowed = shadow_color[3] > 0 and not text.no_shadow
    sx = sy = 0
    if shadowed:
        d = text.shadow_distance_of()
        sx, sy = qround(d * SHADOW_X), qround(d * SHADOW_Y)

    # Only the part of the lens that can show in the frame is bent: the frame's window onto it, widened by the
    # shadow's offset and blur so the shadow is the same as if the whole lens had been made.
    mx, my = (abs(sx) + BLUR_REACH, abs(sy) + BLUR_REACH) if shadowed else (0, 0)
    x0, x1 = max(0, -left - mx), min(w, W - left + mx)
    y0, y1 = max(0, -top - my), min(h, H - top + my)
    if x0 >= x1 or y0 >= y1:
        return frame

    # The lens: each output pixel reads the flat text nearer the centre. Each strip copies out only the piece
    # of the 8-bit flat image its samples touch, so there is never a full-size array copy.
    k = MAX_BULGE * min(max(text.bulge, 0.0), 1.0)
    flat_w, flat_h = flat.width, flat.height
    lw, lh = w * LENS_SCALE, h * LENS_SCALE
    xs = np.arange(x0 * LENS_SCALE, x1 * LENS_SCALE, dtype=np.float32)[None, :]
    dx = (xs + 0.5) / lw * 2 - 1
    out = np.empty((y1 - y0, x1 - x0, 4), dtype=np.uint8)
    for r0 in range(y0, y1, STRIP_ROWS):
        r1 = min(r0 + STRIP_ROWS, y1)
        ys = np.arange(r0 * LENS_SCALE, r1 * LENS_SCALE, dtype=np.float32)[:, None]
        dy = (ys + 0.5) / lh * 2 - 1
        r2 = dx * dx + dy * dy
        scale = np.where(r2 < 1, 1 - k * (1 - r2), 1.0)
        fx, fy = (dx * scale + 1) / 2 * flat_w - 0.5, (dy * scale + 1) / 2 * flat_h - 0.5
        cx0, cy0 = max(0, int(np.floor(fx.min()))), max(0, int(np.floor(fy.min())))
        cx1, cy1 = min(flat_w, int(np.floor(fx.max())) + 2), min(flat_h, int(np.floor(fy.max())) + 2)
        if cx0 >= cx1 or cy0 >= cy1:
            out[r0 - y0:r1 - y0] = 0
            continue
        piece = np.asarray(flat.crop((cx0, cy0, cx1, cy1)))
        big = _bilinear(piece, fx, fy, premultiply=True, origin=(cx0, cy0), full=(flat_w, flat_h))
        small = big.reshape(r1 - r0, LENS_SCALE, x1 - x0, LENS_SCALE, 4).mean(axis=(1, 3))
        a = small[..., 3:4]
        rgb = np.where(a > 0, small[..., :3] * 255.0 / np.maximum(a, 1e-6), 0)
        out[r0 - y0:r1 - y0] = np.dstack([rgb, a]).clip(0, 255).astype(np.uint8)
    lens = Image.fromarray(out, "RGBA")
    left, top = left + x0, top + y0

    if shadowed:
        soft = lens.getchannel("A")
        for _ in range(2):
            soft = soft.filter(ImageFilter.BoxBlur(SHADOW_BLUR))
        soft = soft.point(lambda v: v * shadow_color[3] // 255)
        shadow = Image.new("RGBA", lens.size, shadow_color[:3] + (0,))
        shadow.putalpha(soft)
        frame = _paste(frame, shadow, left + sx, top + sy)
    return _paste(frame, lens, left, top)
