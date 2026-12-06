"""Captions and plain text as one ASS subtitle file for libass. A port of src/captions.cpp."""

from __future__ import annotations

import math
from dataclasses import dataclass

from .. import constants as C
from ..model import Project, Text, Word, parse_color
from . import fonts
from .util import num, qround

W, H = C.WIDTH, C.HEIGHT
TEXT_BOX_PADDING = 18
CAPTION_FONT = "Noto Sans"


@dataclass
class CaptionLine:
    words: list[Word]
    start: float
    end: float

    @property
    def text(self) -> str:
        return " ".join(w.text for w in self.words)


def group_lines(words: list[Word], max_words: int = 3, max_chars: int = 18, max_gap: float = 0.6) -> list[CaptionLine]:
    lines: list[CaptionLine] = []
    current: CaptionLine | None = None
    chars = 0
    for word in words:
        if current is not None:
            full = len(current.words) >= max_words or chars + 1 + len(word.text) > max_chars
            paused = word.start - current.end > max_gap
            if full or paused:
                lines.append(current)
                current, chars = None, 0
        if current is None:
            current = CaptionLine([], word.start, word.end)
        current.words.append(word)
        current.end = word.end
        chars += (1 if chars else 0) + len(word.text)
    if current is not None:
        lines.append(current)
    # Each line stays up until the next starts unless there's a real pause.
    for a, b in zip(lines, lines[1:]):
        if b.start - a.end <= max_gap:
            a.end = b.start
    return lines


def ass_time(seconds: float) -> str:
    cs = max(0, math.floor(seconds * 100.0 + 0.5))
    return f"{cs // 360000}:{cs // 6000 % 60:02d}:{cs // 100 % 60:02d}.{cs % 100:02d}"


def escape(text: str) -> str:
    return text.replace("\\", "⧵").replace("{", "(").replace("}", ")").replace("\n", "\\N")


def _style_color(rgb: tuple[int, int, int], alpha: int = 0) -> str:
    """&HAABBGGRR, alpha 00 opaque."""
    r, g, b = rgb
    return f"&H{alpha:02X}{b:02X}{g:02X}{r:02X}"


def _tag_color(hex_color: str) -> str:
    r, g, b, _ = parse_color(hex_color)
    return f"&H{b:02X}{g:02X}{r:02X}&"


def _color_tag(n: int, rgba: tuple[int, int, int, int]) -> str:
    r, g, b, a = rgba
    return f"\\{n}c&H{b:02X}{g:02X}{r:02X}&\\{n}a&H{255 - a:02X}&"


def _position(x: float, y: float) -> str:
    return f"\\an5\\pos({qround(x * W)},{qround(y * H)})"


def _dialogue(start: float, end: float, style: str, text: str, layer: int = 0) -> str:
    return f"Dialogue: {layer},{ass_time(start)},{ass_time(end)},{style},,0,0,0,,{text}\n"


def _wrap_like_preview(t: Text) -> tuple[str, float]:
    font = fonts.sized_like_preview(t.font_of(), t.bold_of(), t.italic, t.size)
    width = W * 0.94
    lines = fonts.wrap(t.text, font, width, t.spacing_of())
    widest = max((fonts.text_width(font, line, t.spacing_of()) for line in lines), default=0.0)
    return "\n".join(lines), min(widest, width) / 2


def document(project: Project, accent: str) -> str:
    white, black = _style_color((255, 255, 255)), _style_color((0, 0, 0))
    shade = _style_color((0, 0, 0), 0x60)
    font = CAPTION_FONT

    def style(name: str, size: int, border: int, outline: float, back: str) -> str:
        return (f"Style: {name},{font},{size},{white},{white},{black},{back},-1,0,0,0,100,100,0,0,"
                f"{border},{num(outline)},0,5,60,60,0,1\n")

    out = ["[Script Info]\nScriptType: v4.00+\nWrapStyle: 0\nScaledBorderAndShadow: yes\n",
           f"PlayResX: {W}\nPlayResY: {H}\n\n",
           "[V4+ Styles]\nFormat: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, "
           "BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, "
           "Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding\n",
           style("Caption", 84, 1, 7, shade)]
    box_back = _style_color((17, 17, 17), 0x20)
    out.append(f"Style: Box,{font},76,{white},{white},{box_back},{box_back},-1,0,0,0,100,100,0,0,3,14,0,5,60,60,0,1\n")
    out.append(style("Hook", 96, 1, 8, shade))
    out.append(f"Style: HookBox,{font},96,{white},{white},{black},{shade},-1,0,0,0,100,100,0,0,3,"
               f"{TEXT_BOX_PADDING},0,5,60,60,0,1\n")
    out.append("\n[Events]\nFormat: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text\n")

    cap = project.captions
    pos = _position(cap.x, cap.y) + f"\\fs{qround(84 * cap.scale)}"
    box_pos = _position(cap.x, cap.y) + f"\\fs{qround(76 * cap.scale)}"
    accent_tag, reset_tag = f"\\c{_tag_color(accent)}", "\\c&HFFFFFF&"
    for line in group_lines(cap.words):
        n = len(line.words)
        if cap.style in ("highlight", "pop"):
            for i in range(n):
                start = line.start if i == 0 else line.words[i].start
                end = line.words[i + 1].start if i + 1 < n else line.end
                if cap.style == "highlight":
                    parts = [f"{{{accent_tag}}}{escape(w.text.upper())}{{{reset_tag}}}" if j == i
                             else escape(w.text.upper()) for j, w in enumerate(line.words)]
                    out.append(_dialogue(start, end, "Caption", "{" + pos + "}" + " ".join(parts)))
                else:
                    out.append(_dialogue(start, end, "Caption", "{" + pos + "\\fscx70\\fscy70\\t(0,90,\\fscx100\\fscy100)}"
                                         + escape(line.words[i].text.upper())))
        elif cap.style == "box":
            out.append(_dialogue(line.start, line.end, "Box", "{" + box_pos + "}" + escape(line.text)))
        else:
            out.append(_dialogue(line.start, line.end, "Caption", "{" + pos + "}" + escape(line.text.upper())))

    for t in project.texts:
        if not t.text.strip() or t.end <= t.start or t.style == "fisheye":
            continue  # fisheye text is drawn as an image (render/fisheye.py)
        x, y = qround(t.x * W), qround(t.y * H)
        text, anchor = t.text, "\\an5"
        if t.align != "center":
            text, half_width = _wrap_like_preview(t)
            left = t.align == "left"
            anchor = "\\an4" if left else "\\an6"
            x += qround(-half_width if left else half_width)
        tags = f"{anchor}\\fs{t.size}"
        family = t.font_of().replace("\\", "").replace("}", "")
        tags += f"\\fn{family}\\b{1 if t.bold_of() else 0}\\i{1 if t.italic else 0}"
        if t.spacing_of() != 0:
            tags += f"\\fsp{num(t.spacing_of(), 1)}"
        if t.animation == "fade":
            tags += f"\\pos({x},{y})\\fad(250,150)"
        elif t.animation == "pop":
            tags += f"\\pos({x},{y})\\fscx40\\fscy40\\t(0,180,\\fscx100\\fscy100)"
        elif t.animation == "slide":
            tags += f"\\move({x},{y + 160},{x},{y},0,250)\\fad(200,0)"
        else:
            tags += f"\\pos({x},{y})"
        fill, outline = t.color_of("fill"), t.color_of("outline")
        shadow, box = t.color_of("shadow"), t.color_of("box")
        tags += _color_tag(1, fill)
        half = t.thickness / 2
        outlined = box[3] == 0 and outline[3] > 0 and t.outline_width_of() > 0
        thick = _color_tag(3, fill) + f"\\bord{num(half, 2)}\\shad0"
        base = tags
        if box[3] > 0:
            base += _color_tag(3, box)
        elif outlined:
            base += _color_tag(3, outline) + f"\\bord{num(t.outline_width_of() + half, 2)}"
        elif half > 0:
            base += _color_tag(3, fill) + f"\\bord{num(half, 2)}"
        else:
            base += "\\bord0"
        if shadow[3] > 0 and t.shadow_distance_of() > 0 and not t.no_shadow:
            base += _color_tag(4, shadow) + f"\\shad{num(t.shadow_distance_of(), 1)}"
        out.append(_dialogue(t.start, t.end, "HookBox" if box[3] > 0 else "Hook", "{" + base + "}" + escape(text)))
        if half > 0 and (outlined or box[3] > 0):
            out.append(_dialogue(t.start, t.end, "Hook", "{" + tags + thick + "}" + escape(text), 1))
    return "".join(out)
