"""Finding fonts with fontconfig, measuring and wrapping text the way the preview does."""

from __future__ import annotations

import functools
import subprocess

from PIL import ImageFont


class FontError(RuntimeError):
    """Fontconfig is missing, hung, or has no font for the request."""


@functools.lru_cache(maxsize=64)
def font_file(family: str, bold: bool = False, italic: bool = False) -> str:
    pattern = family + (":weight=bold" if bold else "") + (":slant=italic" if italic else "")
    try:
        out = subprocess.run(["fc-match", "-f", "%{file}", pattern], capture_output=True, text=True, timeout=10)
    except FileNotFoundError:
        raise FontError("fontconfig (fc-match) is not installed") from None
    except subprocess.TimeoutExpired:
        raise FontError("fontconfig (fc-match) took too long") from None
    if out.returncode != 0 or not out.stdout:
        raise FontError(f"fontconfig can't find a font for {pattern!r}")
    return out.stdout


@functools.lru_cache(maxsize=256)
def load(family: str, bold: bool, italic: bool, pixel_size: int) -> ImageFont.FreeTypeFont:
    return ImageFont.truetype(font_file(family, bold, italic), max(1, int(pixel_size)))


def sized_like_preview(family: str, bold: bool, italic: bool, size: int) -> ImageFont.FreeTypeFont:
    """The font at the pixel size whose ascent + descent is `size` (how ASS and the preview size text)."""
    ascent, descent = load(family, bold, italic, 1000).getmetrics()
    scale = 1000.0 / (ascent + descent) if ascent + descent > 0 else 1.0
    return load(family, bold, italic, max(1, round(size * scale)))


def text_width(font: ImageFont.FreeTypeFont, text: str, spacing: float = 0.0) -> float:
    return font.getlength(text) + spacing * max(0, len(text) - 1)


def wrap(text: str, font: ImageFont.FreeTypeFont, width: float, spacing: float = 0.0) -> list[str]:
    """Lines broken at spaces, or anywhere inside a word too long for one line."""
    lines: list[str] = []
    for paragraph in text.split("\n"):
        line = ""
        for word in paragraph.split(" "):
            candidate = f"{line} {word}" if line else word
            if text_width(font, candidate, spacing) <= width:
                line = candidate
                continue
            if line:
                lines.append(line)
            while len(word) > 1 and text_width(font, word, spacing) > width:
                cut = len(word) - 1
                while cut > 1 and text_width(font, word[:cut], spacing) > width:
                    cut -= 1
                lines.append(word[:cut])
                word = word[cut:]
            line = word
        lines.append(line.strip())
    return lines
