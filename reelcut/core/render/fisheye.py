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


def _draw_line(draw, xy, line, font, spacing, color, stroke, stroke_color) -> None:
    kw = {"stroke_width": stroke, "stroke_fill": stroke_color} if stroke > 0 else {}
    if spacing == 0:
        draw.text(xy, line, font=font, fill=color, **kw)
        return
    x, y = xy
    for ch in line:
        draw.text((x, y), ch, font=font, fill=color, **kw)
        x += font.getlength(ch) + spacing


def _bilinear(img: np.ndarray, fx: np.ndarray, fy: np.ndarray) -> np.ndarray:
    h, w = img.shape[:2]
    x0, y0 = np.floor(fx).astype(np.int64), np.floor(fy).astype(np.int64)
    tx, ty = (fx - x0)[..., None], (fy - y0)[..., None]

    def at(yy, xx):
        valid = (xx >= 0) & (yy >= 0) & (xx < w) & (yy < h)
        v = img[np.clip(yy, 0, h - 1), np.clip(xx, 0, w - 1)]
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
    if w <= 0 or h <= 0 or w * h * FLAT_SCALE * FLAT_SCALE > 64_000_000:
        return frame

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

    # The lens: each output pixel reads the flat text nearer the centre.
    k = MAX_BULGE * min(max(text.bulge, 0.0), 1.0)
    src = np.asarray(flat, dtype=np.float32)
    pre = src.copy()
    pre[..., :3] *= src[..., 3:4] / 255.0
    lw, lh = w * LENS_SCALE, h * LENS_SCALE
    ys, xs = np.mgrid[0:lh, 0:lw].astype(np.float32)
    dx, dy = (xs + 0.5) / lw * 2 - 1, (ys + 0.5) / lh * 2 - 1
    r2 = dx * dx + dy * dy
    scale = np.where(r2 < 1, 1 - k * (1 - r2), 1.0)
    big = _bilinear(pre, (dx * scale + 1) / 2 * flat.width - 0.5, (dy * scale + 1) / 2 * flat.height - 0.5)
    small = big.reshape(h, LENS_SCALE, w, LENS_SCALE, 4).mean(axis=(1, 3))
    a = small[..., 3:4]
    rgb = np.where(a > 0, small[..., :3] * 255.0 / np.maximum(a, 1e-6), 0)
    lens = Image.fromarray(np.dstack([rgb, a]).clip(0, 255).astype(np.uint8), "RGBA")

    left, top = qround(text.x * W - w / 2), qround(text.y * H - h / 2)
    shadow_color = text.color_of("shadow")
    if shadow_color[3] > 0 and not text.no_shadow:
        soft = lens.getchannel("A")
        for _ in range(2):
            soft = soft.filter(ImageFilter.BoxBlur(SHADOW_BLUR))
        soft = soft.point(lambda v: v * shadow_color[3] // 255)
        shadow = Image.new("RGBA", lens.size, shadow_color[:3] + (0,))
        shadow.putalpha(soft)
        d = text.shadow_distance_of()
        frame = _paste(frame, shadow, left + qround(d * SHADOW_X), top + qround(d * SHADOW_Y))
    return _paste(frame, lens, left, top)
