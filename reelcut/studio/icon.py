"""The Reel Studio app icon: a play button on a phone, on the accent colour. Drawn with Pillow."""

from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageDraw

SIZE = 256
ACCENT = (255, 90, 54, 255)
DARK = (22, 22, 26, 255)
DEFAULT = Path(__file__).resolve().parents[2] / "assets" / "icon.png"


def make_icon(out: Path = DEFAULT, size: int = SIZE) -> Path:
    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    s = size / SIZE
    draw.rounded_rectangle((16 * s, 16 * s, 240 * s, 240 * s), radius=56 * s, fill=ACCENT)
    draw.rounded_rectangle((84 * s, 40 * s, 172 * s, 216 * s), radius=18 * s, fill=DARK)
    draw.polygon([(112 * s, 96 * s), (112 * s, 160 * s), (152 * s, 128 * s)], fill=ACCENT)
    out = Path(out)
    out.parent.mkdir(parents=True, exist_ok=True)
    img.save(out, "PNG")
    return out
