# Core + Headless Export Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A pure-Python Reelcut core (project model, undoable edits, timeline math, ffmpeg render graph, text/look rendering, old-project importer) and a `reelcut` CLI that exports a project to a finished MP4 without any window.

**Architecture:** `reelcut/core` holds dataclasses, Commands and pure functions that turn a project into an ffmpeg invocation. `reelcut/core/render/prepare.py` writes the small work files the graph needs (ASS subtitles, `.cube` LUTs, fisheye PNGs). `reelcut/export.py` runs ffmpeg (NVENC, then libx264), reports progress and checks the output. The render graph is a faithful port of `~/reelcut/src/exportgraph.cpp`, `effects.cpp`, `bodyeffects.cpp`, `captions.cpp`, `filters.cpp`, `colorgrade.cpp` and `fisheyetext.cpp`, and a parity test compares our output with the C++ build's.

**Tech Stack:** Python 3.13 (uv-managed venv), Pillow, numpy, ffmpeg/ffprobe 9.1 with libass and h264_nvenc, fontconfig (`fc-match`), pytest.

## Global Constraints

- Repo: `/home/jp/reelcut-py`. Never modify `/home/jp/reelcut` (the C++ app). Read it for reference only.
- Python: `requires-python = ">=3.13,<3.14"`, run everything through `uv run`. System Python is 3.15: do not use it.
- Output frame is always 1080×1920. `fps` is 30 (default) or 60.
- `reelcut/core` must not import Qt, must not use the network, and only writes files when a function is explicitly about writing (`projectfile.save`, `render/prepare.py`).
- Out-of-range values are rejected with `ValidationError(path, message)`, never clamped silently. The importer is the one place that clamps (old files may hold out-of-range values, like the C++ loader allowed).
- Every item (clip, track, text, effect) has a stable string id (`clip_1a2b3c4d`). Nothing in the public API addresses items by index.
- Media paths are absolute in memory. In the `.reel` file they are stored relative to the file (absolute when more than three `..` would be needed).
- Saves are atomic: write a temp file in the same folder, fsync, `os.replace`.
- Tests that run ffmpeg renders are marked `@pytest.mark.slow`. `uv run pytest -m "not slow"` must stay under 30 s.
- Commit after every task with a message ending in `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`.

## Scope notes (deferred on purpose)

- `reelcut import --config` (accounts, schedules): sub-project 5, the first one that uses accounts.
- Placeholders in the project: sub-project 5 (remix and schedule), as an additive optional field, still schema 1.
- Generating person masks for body effects: sub-project 4. Here, `export` accepts a `masks` mapping. A clip with a body effect and no mask renders without the effect and the result carries a warning.
- Rolling backups and change events: sub-project 2 (daemon).

## File structure

```
pyproject.toml, .python-version, .gitignore
reelcut/__init__.py               version
reelcut/cli.py                    argparse entry point: new, export, frame, photos, import, probe
reelcut/media.py                  ffprobe → MediaInfo; clip_from_file()
reelcut/export.py                 export(), render_frame(), export_photos(); runs ffmpeg
reelcut/core/__init__.py
reelcut/core/constants.py         frame size, fps choices, id tables (transitions, effects, bodies, filters, …)
reelcut/core/ids.py               new_id(prefix)
reelcut/core/model.py             dataclasses, to_dict/from_dict/convert, validation
reelcut/core/projectfile.py       load/save .reel (relative paths, atomic)
reelcut/core/timeline.py          overlap, clip_starts, duration, locate
reelcut/core/edits.py             SetProps/Insert/Remove/Move/Batch, History
reelcut/core/ops.py               add_clips, split, trim, cut_ranges, move_clip, add_text, add_effect, add_overlay
reelcut/core/importer.py          old C++ .reel JSON → Project
reelcut/core/render/__init__.py
reelcut/core/render/util.py       num, qround, even
reelcut/core/render/looks.py      filter library + color wheels → .cube text
reelcut/core/render/fonts.py      fc-match lookup, measuring, wrapping
reelcut/core/render/ass.py        captions + plain text → ASS document
reelcut/core/render/fisheye.py    fisheye text → RGBA PNG
reelcut/core/render/clips.py      per-clip chains, framing, motion, atempo, joining
reelcut/core/render/fx.py         video effects + body effects filter chains
reelcut/core/render/graph.py      Assets + export_args / frame_args
reelcut/core/render/prepare.py    writes ASS, cubes, fisheye PNGs into a work dir → Assets
tests/conftest.py                 synthetic media fixtures, project builders
tests/test_*.py                   one file per module
```

---

### Task 1: Project scaffold

**Files:**
- Create: `pyproject.toml`, `.python-version`, `.gitignore`, `reelcut/__init__.py`, `reelcut/cli.py`, `reelcut/core/__init__.py`, `reelcut/core/render/__init__.py`, `tests/conftest.py`, `tests/test_cli.py`

**Interfaces:**
- Produces: `reelcut.__version__: str`; `reelcut.cli.main(argv: list[str] | None = None) -> int`; console script `reelcut`; pytest fixture `media` (session-scoped `dict[str, str]` of absolute paths: `"landscape"`, `"portrait"`, `"silent"`, `"photo"`, `"song"`, `"mask"`).

- [ ] **Step 1: Write the project files**

`pyproject.toml`:
```toml
[project]
name = "reelcut"
version = "0.1.0"
description = "Vertical reel editor for Omarchy"
requires-python = ">=3.13,<3.14"
dependencies = ["pillow>=11", "numpy>=2.1"]

[project.scripts]
reelcut = "reelcut.cli:main"

[dependency-groups]
dev = ["pytest>=8", "pytest-timeout>=2.3"]

[build-system]
requires = ["hatchling"]
build-backend = "hatchling.build"

[tool.pytest.ini_options]
testpaths = ["tests"]
markers = ["slow: renders real video with ffmpeg"]
timeout = 600
```

`.python-version`:
```
3.13
```

`.gitignore`:
```
.venv/
__pycache__/
*.pyc
.pytest_cache/
/out/
```

`reelcut/__init__.py`:
```python
"""Reelcut: vertical reels for Instagram, Facebook, YouTube Shorts and TikTok."""

__version__ = "0.1.0"
```

`reelcut/core/__init__.py` and `reelcut/core/render/__init__.py`: empty files.

- [ ] **Step 2: Write the failing CLI test**

`tests/test_cli.py`:
```python
import subprocess

from reelcut import __version__
from reelcut.cli import main


def test_version_flag(capsys):
    assert main(["--version"]) == 0
    assert capsys.readouterr().out.strip() == f"reelcut {__version__}"


def test_console_script_installed():
    out = subprocess.run(["uv", "run", "reelcut", "--version"], capture_output=True, text=True, check=True)
    assert out.stdout.strip() == f"reelcut {__version__}"
```

- [ ] **Step 3: Run it to verify it fails**

Run: `cd /home/jp/reelcut-py && uv sync && uv run pytest tests/test_cli.py -v`
Expected: FAIL with `ModuleNotFoundError: No module named 'reelcut.cli'`

- [ ] **Step 4: Write the CLI stub**

`reelcut/cli.py`:
```python
"""The reelcut command."""

from __future__ import annotations

import argparse
import sys

from . import __version__


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="reelcut", description="Make vertical reels.")
    parser.add_argument("--version", action="store_true", help="print the version and exit")
    parser.add_subparsers(dest="command")
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(sys.argv[1:] if argv is None else argv)
    if args.version:
        print(f"reelcut {__version__}")
        return 0
    parser.print_help()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
```

- [ ] **Step 5: Write the shared media fixture**

`tests/conftest.py`:
```python
"""Synthetic media made once per test session with ffmpeg's built-in sources."""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest


def _ffmpeg(*args: str) -> None:
    subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", *args], check=True, timeout=120)


@pytest.fixture(scope="session")
def media(tmp_path_factory) -> dict[str, str]:
    d: Path = tmp_path_factory.mktemp("media")
    files = {
        "landscape": d / "landscape.mp4",
        "portrait": d / "portrait.mp4",
        "silent": d / "silent.mp4",
        "photo": d / "photo.png",
        "song": d / "song.m4a",
        "mask": d / "mask.mp4",
    }
    _ffmpeg("-f", "lavfi", "-i", "testsrc2=size=1280x720:rate=30:duration=4",
            "-f", "lavfi", "-i", "sine=frequency=440:duration=4",
            "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", "-shortest", str(files["landscape"]))
    _ffmpeg("-f", "lavfi", "-i", "smptehdbars=size=720x1280:rate=30:duration=4",
            "-f", "lavfi", "-i", "sine=frequency=660:duration=4",
            "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", "-shortest", str(files["portrait"]))
    _ffmpeg("-f", "lavfi", "-i", "testsrc=size=1080x1920:rate=30:duration=3",
            "-c:v", "libx264", "-pix_fmt", "yuv420p", str(files["silent"]))
    _ffmpeg("-f", "lavfi", "-i", "mandelbrot=size=1200x1600", "-frames:v", "1", str(files["photo"]))
    _ffmpeg("-f", "lavfi", "-i", "sine=frequency=220:duration=12", "-c:a", "aac", str(files["song"]))
    # A white disc on black: stands in for a person mask.
    _ffmpeg("-f", "lavfi", "-i", "color=black:size=1280x720:rate=30:duration=4",
            "-vf", "geq=lum='if(lt(hypot(X-640,Y-360),250),255,0)':cb=128:cr=128",
            "-c:v", "libx264", "-pix_fmt", "yuv420p", str(files["mask"]))
    return {k: str(v) for k, v in files.items()}
```

- [ ] **Step 6: Run the tests to verify they pass**

Run: `uv run pytest tests/test_cli.py -v`
Expected: 2 passed

- [ ] **Step 7: Commit**

```bash
git add -A
git commit -m "Scaffold the reelcut package, CLI stub and test media

Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```

---

### Task 2: Constants and ids

**Files:**
- Create: `reelcut/core/constants.py`, `reelcut/core/ids.py`
- Test: `tests/test_constants.py`

**Interfaces:**
- Produces: `constants` names: `WIDTH`, `HEIGHT`, `FPS_CHOICES`, `DEFAULT_FPS`, `MIN_CLIP_SECONDS`, `PHOTO_SECONDS`, `MAX_PHOTO_SECONDS`, `MAX_START_SECONDS`, `DEFAULT_ACCENT`, `TRANSITIONS: dict[str, tuple[str, str]]` (id → (label, xfade name)), `TRANSITION_DEFAULT_SECONDS`, `TRANSITION_MIN_SECONDS`, `TRANSITION_MAX_SECONDS`, `EFFECTS: dict[str, str]`, `EFFECT_DEFAULT_SECONDS`, `BODY_EFFECTS: dict[str, str]`, `FILTERS: dict[str, str]`, `MOTIONS`, `ANIMATIONS`, `TEXT_STYLES`, `ALIGNS`, `CAPTION_STYLES`, `PLATFORMS`. `ids.new_id(prefix: str) -> str`.

- [ ] **Step 1: Write the failing test**

`tests/test_constants.py`:
```python
import re

from reelcut.core import constants as C
from reelcut.core.ids import new_id


def test_tables_match_the_cpp_app():
    assert len(C.TRANSITIONS) == 15
    assert C.TRANSITIONS["dip-black"] == ("Dip to Black", "fadeblack")
    assert len(C.EFFECTS) == 13
    assert len(C.BODY_EFFECTS) == 5
    assert len(C.FILTERS) == 20
    assert (C.WIDTH, C.HEIGHT) == (1080, 1920)
    assert C.FPS_CHOICES == (30, 60)


def test_new_id_format_and_uniqueness():
    ids = {new_id("clip") for _ in range(2000)}
    assert len(ids) == 2000
    assert all(re.fullmatch(r"clip_[0-9a-f]{8}", i) for i in ids)
```

- [ ] **Step 2: Run it to verify it fails**

Run: `uv run pytest tests/test_constants.py -v`
Expected: FAIL with `ModuleNotFoundError`

- [ ] **Step 3: Write the modules**

`reelcut/core/constants.py`:
```python
"""Fixed numbers and the id tables every part of Reelcut agrees on.

The tables are the C++ app's (src/transitions.cpp, effects.cpp, bodyeffects.cpp,
filters.cpp), so imported projects keep their looks.
"""

WIDTH = 1080
HEIGHT = 1920
FPS_CHOICES = (30, 60)
DEFAULT_FPS = 30
MIN_CLIP_SECONDS = 1 / 30
PHOTO_SECONDS = 2.5
MAX_PHOTO_SECONDS = 30.0
MAX_START_SECONDS = 24 * 3600.0
DEFAULT_ACCENT = "#FFD60A"

# id -> (label, ffmpeg xfade transition name)
TRANSITIONS: dict[str, tuple[str, str]] = {
    "dissolve": ("Dissolve", "fade"),
    "dip-black": ("Dip to Black", "fadeblack"),
    "flash": ("Flash", "fadewhite"),
    "fade-grey": ("Fade Through Grey", "fadegrays"),
    "wipe-left": ("Wipe Left", "wipeleft"),
    "wipe-up": ("Wipe Up", "wipeup"),
    "slide-left": ("Slide Left", "slideleft"),
    "slide-up": ("Slide Up", "slideup"),
    "cover-left": ("Cover", "coverleft"),
    "iris": ("Iris", "circleopen"),
    "clock": ("Clock", "radial"),
    "zoom": ("Zoom", "zoomin"),
    "pixelate": ("Pixelate", "pixelize"),
    "blur": ("Blur", "hblur"),
    "squeeze": ("Squeeze", "squeezeh"),
}
TRANSITION_DEFAULT_SECONDS = 0.5
TRANSITION_MIN_SECONDS = 0.1
TRANSITION_MAX_SECONDS = 2.0

EFFECTS: dict[str, str] = {
    "shake": "Shake",
    "zoom-pulse": "Zoom Pulse",
    "strobe": "Strobe",
    "vhs": "VHS",
    "rgb-split": "RGB Split",
    "glitch": "Glitch",
    "vignette": "Vignette",
    "blur": "Blur",
    "grain": "Film Grain",
    "mono-flicker": "Mono Flicker",
    "invert": "Invert",
    "mirror": "Mirror",
    "light-trails": "Light Trails",
}
EFFECT_DEFAULT_SECONDS = 1.5

BODY_EFFECTS: dict[str, str] = {
    "background-blur": "Background Blur",
    "color-pop": "Color Pop",
    "spotlight": "Spotlight",
    "neon-outline": "Neon Outline",
    "backdrop": "Backdrop",
}

FILTERS: dict[str, str] = {
    "daylight": "Daylight",
    "golden-hour": "Golden Hour",
    "harbor": "Harbor",
    "faded-print": "Faded Print",
    "silver": "Silver",
    "charcoal": "Charcoal",
    "sepia-ink": "Sepia Ink",
    "night-city": "Night City",
    "mint": "Mint",
    "rosewater": "Rosewater",
    "desert": "Desert",
    "arctic": "Arctic",
    "moss": "Moss",
    "copper": "Copper",
    "overcast": "Overcast",
    "punch": "Punch",
    "lavender-haze": "Lavender Haze",
    "cross-process": "Cross Process",
    "bleach-bypass": "Bleach Bypass",
    "cozy": "Cozy",
}

MOTIONS = ("none", "zoom-in", "zoom-out", "pan-left", "pan-right")
ANIMATIONS = ("none", "fade", "pop", "slide")
TEXT_STYLES = ("plain", "fisheye")
ALIGNS = ("left", "center", "right")
CAPTION_STYLES = ("highlight", "pop", "bold", "box")
PLATFORMS = ("instagram", "facebook", "youtube", "tiktok")
```

`reelcut/core/ids.py`:
```python
"""Stable ids for project items."""

import secrets


def new_id(prefix: str) -> str:
    """A fresh id such as clip_1a2b3c4d."""
    return f"{prefix}_{secrets.token_hex(4)}"
```

- [ ] **Step 4: Run the tests to verify they pass**

Run: `uv run pytest tests/test_constants.py -v`
Expected: 2 passed

- [ ] **Step 5: Commit**

```bash
git add -A
git commit -m "Add the shared constants and id generator

Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```

---

### Task 3: The project model

**Files:**
- Create: `reelcut/core/model.py`
- Test: `tests/test_model.py`

**Interfaces:**
- Consumes: `constants`, `ids.new_id`.
- Produces:
  - `class ValidationError(ValueError)` with `.path: str`, `.message: str`
  - `parse_color(value: str) -> tuple[int, int, int, int]` (accepts `#RRGGBB` / `#RRGGBBAA`)
  - Dataclasses: `Wheel(x, y, master)`, `Grade(lift, gamma, gain, offset, contrast=1.0, pivot=0.435, saturation=1.0, hue=0.0, temperature=0.0, tint=0.0)` with `.is_neutral()`, `Placement(start=0, scale=1, x=0.5, y=0.5)`, `Clip(path, in_=0, out=0, speed=1, zoom=1, pan_x=0, pan_y=0, width=0, height=0, audio=True, source_duration=0, still=False, motion="none", transition=None, transition_seconds=0.5, body=None, body_amount=0.8, grade=Grade(), place=None, id=...)` with `.duration` property, `Track(kind="main", items=[], id=...)`, `Text(...)` with `font_of() bold_of() outline_width_of() shadow_distance_of() spacing_of() color_of(part)`, `Effect(kind, start=0, end=1.5, intensity=0.6, speed=0.5, id=...)`, `Word(text, start, end)`, `Captions(words=[], style="highlight", x=0.4583…, y=0.6823…, scale=1, auto=True)`, `Music(path=None, volume=0.35, offset=0, duck=True)`, `Look(exposure=0, contrast=0, saturation=0, temperature=0, lut=None, filter=None, filter_amount=1, grade=Grade())` with `.is_neutral()`, `Post(caption="", hashtags="", platform="instagram", titles={})`, `Project(schema=1, fps=30, tracks=[Track("main")], texts=[], effects=[], captions, music, look, post)` with `.clips` (main track items) and `.validate()`.
  - `to_dict(obj) -> Any` (JSON-ready; `Clip.in_` is written as `"in"`)
  - `from_dict(cls, data, path="") -> instance` and `convert(hint, value, path) -> Any` (raise `ValidationError` on wrong types or unknown fields)
  - Every `validate(path)` raises the first `ValidationError` found.

- [ ] **Step 1: Write the failing tests**

`tests/test_model.py`:
```python
import pytest

from reelcut.core.model import (
    Clip, Effect, Placement, Project, Text, Track, ValidationError, Word, from_dict, parse_color, to_dict,
)


def make_project() -> Project:
    p = Project()
    p.clips.append(Clip("/media/a.mp4", in_=0.0, out=3.0, source_duration=10.0, width=1920, height=1080))
    p.texts.append(Text(text="Hello", start=0.5, end=2.0))
    p.effects.append(Effect("shake", start=1.0, end=2.0))
    p.captions.words = [Word("hi", 0.1, 0.4), Word("there", 0.4, 0.9)]
    return p


def test_default_project_with_content_validates():
    make_project().validate()


def test_round_trip_is_lossless():
    p = make_project()
    data = to_dict(p)
    assert data["tracks"][0]["items"][0]["in"] == 0.0
    assert "in_" not in data["tracks"][0]["items"][0]
    again = from_dict(Project, data)
    assert to_dict(again) == data


def test_out_of_range_is_rejected_with_its_path():
    p = make_project()
    p.clips[0].speed = 5.0
    with pytest.raises(ValidationError) as err:
        p.validate()
    assert err.value.path == "tracks[0].items[0].speed"


def test_unknown_field_is_rejected():
    data = to_dict(make_project())
    data["texts"][0]["colour"] = "#fff"
    with pytest.raises(ValidationError) as err:
        from_dict(Project, data)
    assert err.value.path.endswith("texts[0].colour")


def test_wrong_type_is_rejected():
    data = to_dict(make_project())
    data["fps"] = "thirty"
    with pytest.raises(ValidationError):
        from_dict(Project, data)


def test_overlay_clips_need_placement_and_no_overlap():
    p = make_project()
    track = Track(kind="overlay")
    track.items.append(Clip("/media/b.mp4", out=2.0, source_duration=5.0, place=Placement(start=0.0)))
    track.items.append(Clip("/media/b.mp4", out=2.0, source_duration=5.0, place=Placement(start=1.0)))
    p.tracks.append(track)
    with pytest.raises(ValidationError, match="overlap"):
        p.validate()
    track.items[1].place.start = 2.0
    p.validate()
    track.items[1].place = None
    with pytest.raises(ValidationError, match="placement"):
        p.validate()


def test_duplicate_ids_are_rejected():
    p = make_project()
    p.texts.append(Text(text="Again", id=p.texts[0].id))
    with pytest.raises(ValidationError, match="used twice"):
        p.validate()


def test_photo_rules():
    p = Project()
    p.clips.append(Clip("/media/p.png", out=2.5, still=True, audio=False, source_duration=30.0))
    p.validate()
    p.clips[0].audio = True
    with pytest.raises(ValidationError, match="sound"):
        p.validate()


def test_text_defaults_follow_the_style():
    plain = Text(text="x")
    fish = Text(text="x", style="fisheye")
    assert plain.font_of() == "Noto Sans" and plain.bold_of() is True
    assert fish.font_of() == "Liberation Serif" and fish.bold_of() is False
    assert plain.color_of("fill") == (255, 255, 255, 255)
    assert fish.color_of("fill") == (255, 238, 0, 255)
    assert fish.color_of("shadow") == (0, 0, 0, 0x8C)
    assert plain.outline_width_of() == 8 and fish.outline_width_of() == 0


def test_bad_color_is_rejected():
    p = make_project()
    p.texts[0].fill = "yellow"
    with pytest.raises(ValidationError, match="#RRGGBB"):
        p.validate()


def test_parse_color():
    assert parse_color("#102030") == (16, 32, 48, 255)
    assert parse_color("#10203040") == (16, 32, 48, 64)


def test_clip_duration_uses_speed():
    assert Clip("/a.mp4", in_=1.0, out=5.0, speed=2.0).duration == 2.0
```

- [ ] **Step 2: Run them to verify they fail**

Run: `uv run pytest tests/test_model.py -v`
Expected: FAIL with `ModuleNotFoundError: No module named 'reelcut.core.model'`

- [ ] **Step 3: Write the model**

`reelcut/core/model.py`:
```python
"""The project: plain dataclasses, JSON in and out, and validation.

Every value has a documented range. A value outside it raises ValidationError
naming the field (for example "tracks[0].items[2].speed"); nothing is clamped.
"""

from __future__ import annotations

import math
import re
import types
import typing
from dataclasses import dataclass, field, fields, is_dataclass

from . import constants as C
from .ids import new_id

SCHEMA = 1
_COLOR = re.compile(r"^#[0-9a-fA-F]{6}([0-9a-fA-F]{2})?$")
_RENAMES = {"in_": "in"}
_UNRENAMES = {v: k for k, v in _RENAMES.items()}


class ValidationError(ValueError):
    def __init__(self, path: str, message: str):
        super().__init__(f"{path}: {message}")
        self.path = path
        self.message = message


def check_range(path: str, value, lo: float, hi: float) -> None:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        raise ValidationError(path, f"must be a number, got {value!r}")
    if value < lo or value > hi:
        raise ValidationError(path, f"must be between {lo:g} and {hi:g}, got {value:g}")


def check_choice(path: str, value, choices) -> None:
    if value not in choices:
        raise ValidationError(path, f"must be one of {', '.join(map(str, choices))}, got {value!r}")


def check_color(path: str, value) -> None:
    if value is not None and not (isinstance(value, str) and _COLOR.match(value)):
        raise ValidationError(path, f"must be #RRGGBB or #RRGGBBAA, got {value!r}")


def parse_color(value: str) -> tuple[int, int, int, int]:
    h = value.lstrip("#")
    a = int(h[6:8], 16) if len(h) == 8 else 255
    return int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16), a


@dataclass
class Wheel:
    x: float = 0.0
    y: float = 0.0
    master: float = 0.0

    def is_neutral(self) -> bool:
        return self.x == 0.0 and self.y == 0.0 and self.master == 0.0

    def validate(self, path: str) -> None:
        for name in ("x", "y", "master"):
            check_range(f"{path}.{name}", getattr(self, name), -1.0, 1.0)
        if math.hypot(self.x, self.y) > 1.0 + 1e-9:
            raise ValidationError(path, "the puck must stay inside the wheel (x² + y² ≤ 1)")


@dataclass
class Grade:
    lift: Wheel = field(default_factory=Wheel)
    gamma: Wheel = field(default_factory=Wheel)
    gain: Wheel = field(default_factory=Wheel)
    offset: Wheel = field(default_factory=Wheel)
    contrast: float = 1.0
    pivot: float = 0.435
    saturation: float = 1.0
    hue: float = 0.0
    temperature: float = 0.0
    tint: float = 0.0

    def is_neutral(self) -> bool:
        return (
            all(w.is_neutral() for w in (self.lift, self.gamma, self.gain, self.offset))
            and self.contrast == 1.0 and self.saturation == 1.0 and self.hue == 0.0
            and self.temperature == 0.0 and self.tint == 0.0
        )

    def validate(self, path: str) -> None:
        for name in ("lift", "gamma", "gain", "offset"):
            getattr(self, name).validate(f"{path}.{name}")
        check_range(f"{path}.contrast", self.contrast, 0.0, 2.0)
        check_range(f"{path}.pivot", self.pivot, 0.0, 1.0)
        check_range(f"{path}.saturation", self.saturation, 0.0, 2.0)
        check_range(f"{path}.hue", self.hue, -180.0, 180.0)
        check_range(f"{path}.temperature", self.temperature, -1.0, 1.0)
        check_range(f"{path}.tint", self.tint, -1.0, 1.0)


@dataclass
class Placement:
    """Where an overlay clip sits: its start on the timeline and its box on the frame."""

    start: float = 0.0
    scale: float = 1.0
    x: float = 0.5
    y: float = 0.5

    def validate(self, path: str) -> None:
        check_range(f"{path}.start", self.start, 0.0, C.MAX_START_SECONDS)
        check_range(f"{path}.scale", self.scale, 0.1, 1.0)
        check_range(f"{path}.x", self.x, 0.0, 1.0)
        check_range(f"{path}.y", self.y, 0.0, 1.0)


@dataclass
class Clip:
    path: str
    in_: float = 0.0
    out: float = 0.0
    speed: float = 1.0
    zoom: float = 1.0
    pan_x: float = 0.0
    pan_y: float = 0.0
    width: int = 0
    height: int = 0
    audio: bool = True
    source_duration: float = 0.0
    still: bool = False
    motion: str = "none"
    transition: str | None = None
    transition_seconds: float = C.TRANSITION_DEFAULT_SECONDS
    body: str | None = None
    body_amount: float = 0.8
    grade: Grade = field(default_factory=Grade)
    place: Placement | None = None
    id: str = field(default_factory=lambda: new_id("clip"))

    @property
    def duration(self) -> float:
        """Seconds on the timeline."""
        return (self.out - self.in_) / self.speed

    def validate(self, path: str) -> None:
        if not isinstance(self.path, str) or not self.path:
            raise ValidationError(f"{path}.path", "must not be empty")
        check_range(f"{path}.in", self.in_, 0.0, C.MAX_START_SECONDS)
        check_range(f"{path}.out", self.out, 0.0, C.MAX_START_SECONDS)
        if self.out - self.in_ < C.MIN_CLIP_SECONDS - 1e-9:
            raise ValidationError(f"{path}.out", f"must be at least {C.MIN_CLIP_SECONDS:.3f} s after in")
        check_range(f"{path}.speed", self.speed, 0.25, 4.0)
        check_range(f"{path}.zoom", self.zoom, 1.0, 3.0)
        check_range(f"{path}.pan_x", self.pan_x, -1.0, 1.0)
        check_range(f"{path}.pan_y", self.pan_y, -1.0, 1.0)
        if self.width < 0 or self.height < 0:
            raise ValidationError(f"{path}.width", "width and height can't be negative")
        if self.still:
            if self.audio:
                raise ValidationError(f"{path}.audio", "a photo has no sound")
            if self.speed != 1.0:
                raise ValidationError(f"{path}.speed", "a photo plays at speed 1")
            if self.duration > C.MAX_PHOTO_SECONDS + 1e-9:
                raise ValidationError(f"{path}.out", f"a photo shows for at most {C.MAX_PHOTO_SECONDS:g} s")
        elif self.source_duration > 0 and self.out > self.source_duration + 1e-6:
            raise ValidationError(f"{path}.out", f"is past the end of the source ({self.source_duration:g} s)")
        check_choice(f"{path}.motion", self.motion, C.MOTIONS)
        if self.transition is not None:
            check_choice(f"{path}.transition", self.transition, tuple(C.TRANSITIONS))
        check_range(f"{path}.transition_seconds", self.transition_seconds,
                    C.TRANSITION_MIN_SECONDS, C.TRANSITION_MAX_SECONDS)
        if self.body is not None:
            check_choice(f"{path}.body", self.body, tuple(C.BODY_EFFECTS))
        check_range(f"{path}.body_amount", self.body_amount, 0.0, 1.0)
        self.grade.validate(f"{path}.grade")
        if self.place is not None:
            self.place.validate(f"{path}.place")


@dataclass
class Track:
    kind: str = "main"
    items: list[Clip] = field(default_factory=list)
    id: str = field(default_factory=lambda: new_id("trk"))


@dataclass
class Text:
    text: str = ""
    start: float = 0.0
    end: float = 3.0
    x: float = 0.5
    y: float = 0.2
    size: int = 96
    animation: str = "pop"
    style: str = "plain"
    bulge: float = 0.6
    fill: str | None = None
    outline: str | None = None
    shadow: str | None = None
    box: str | None = None
    font: str | None = None
    bold: bool | None = None
    italic: bool = False
    outline_width: float | None = None
    shadow_distance: float | None = None
    letter_spacing: float | None = None
    no_shadow: bool = False
    thickness: float = 0.0
    align: str = "center"
    id: str = field(default_factory=lambda: new_id("txt"))

    def font_of(self) -> str:
        return self.font or ("Liberation Serif" if self.style == "fisheye" else "Noto Sans")

    def bold_of(self) -> bool:
        return self.bold if self.bold is not None else self.style != "fisheye"

    def outline_width_of(self) -> float:
        if self.outline_width is not None:
            return self.outline_width
        return 0.0 if self.style == "fisheye" else 8.0

    def shadow_distance_of(self) -> float:
        if self.shadow_distance is not None:
            return self.shadow_distance
        return 6.0 if self.style == "fisheye" else 5.0

    def spacing_of(self) -> float:
        return self.letter_spacing or 0.0

    def color_of(self, part: str) -> tuple[int, int, int, int]:
        """The color a part draws in, with the style's default filled in."""
        value = getattr(self, part)
        if value is None:
            fisheye = self.style == "fisheye"
            value = {
                "fill": "#FFEE00FF" if fisheye else "#FFFFFFFF",
                "outline": "#000000FF",
                "shadow": "#0000008C" if fisheye else "#00000000",
                "box": "#00000000",
            }[part]
        return parse_color(value)

    def validate(self, path: str) -> None:
        if not isinstance(self.text, str):
            raise ValidationError(f"{path}.text", "must be text")
        check_range(f"{path}.start", self.start, 0.0, C.MAX_START_SECONDS)
        check_range(f"{path}.end", self.end, 0.0, C.MAX_START_SECONDS)
        if self.end - self.start < C.MIN_CLIP_SECONDS - 1e-9:
            raise ValidationError(f"{path}.end", "must come after start")
        check_range(f"{path}.x", self.x, 0.0, 1.0)
        check_range(f"{path}.y", self.y, 0.0, 1.0)
        if isinstance(self.size, bool) or not isinstance(self.size, int):
            raise ValidationError(f"{path}.size", "must be a whole number")
        check_range(f"{path}.size", self.size, 40, 200)
        check_choice(f"{path}.animation", self.animation, C.ANIMATIONS)
        check_choice(f"{path}.style", self.style, C.TEXT_STYLES)
        check_range(f"{path}.bulge", self.bulge, 0.0, 1.0)
        for part in ("fill", "outline", "shadow", "box"):
            check_color(f"{path}.{part}", getattr(self, part))
        if self.outline_width is not None:
            check_range(f"{path}.outline_width", self.outline_width, 0.0, 30.0)
        if self.shadow_distance is not None:
            check_range(f"{path}.shadow_distance", self.shadow_distance, 0.0, 30.0)
        if self.letter_spacing is not None:
            check_range(f"{path}.letter_spacing", self.letter_spacing, -20.0, 60.0)
        check_range(f"{path}.thickness", self.thickness, 0.0, 20.0)
        check_choice(f"{path}.align", self.align, C.ALIGNS)


@dataclass
class Effect:
    kind: str
    start: float = 0.0
    end: float = C.EFFECT_DEFAULT_SECONDS
    intensity: float = 0.6
    speed: float = 0.5
    id: str = field(default_factory=lambda: new_id("fx"))

    def validate(self, path: str) -> None:
        check_choice(f"{path}.kind", self.kind, tuple(C.EFFECTS))
        check_range(f"{path}.start", self.start, 0.0, C.MAX_START_SECONDS)
        check_range(f"{path}.end", self.end, 0.0, C.MAX_START_SECONDS)
        if self.end - self.start < C.MIN_CLIP_SECONDS - 1e-9:
            raise ValidationError(f"{path}.end", "must come after start")
        check_range(f"{path}.intensity", self.intensity, 0.0, 1.0)
        check_range(f"{path}.speed", self.speed, 0.0, 1.0)


@dataclass
class Word:
    text: str
    start: float
    end: float

    def validate(self, path: str) -> None:
        check_range(f"{path}.start", self.start, 0.0, C.MAX_START_SECONDS)
        check_range(f"{path}.end", self.end, self.start, C.MAX_START_SECONDS)


@dataclass
class Captions:
    words: list[Word] = field(default_factory=list)
    style: str = "highlight"
    x: float = (40 + 950) / 2 / 1080
    y: float = (1500 - 190) / 1920
    scale: float = 1.0
    auto: bool = True

    def validate(self, path: str) -> None:
        for i, w in enumerate(self.words):
            w.validate(f"{path}.words[{i}]")
        check_choice(f"{path}.style", self.style, C.CAPTION_STYLES)
        check_range(f"{path}.x", self.x, 0.0, 1.0)
        check_range(f"{path}.y", self.y, 0.0, 1.0)
        check_range(f"{path}.scale", self.scale, 0.5, 2.0)


@dataclass
class Music:
    path: str | None = None
    volume: float = 0.35
    offset: float = 0.0
    duck: bool = True

    def validate(self, path: str) -> None:
        check_range(f"{path}.volume", self.volume, 0.0, 2.0)
        check_range(f"{path}.offset", self.offset, 0.0, C.MAX_START_SECONDS)


@dataclass
class Look:
    exposure: float = 0.0
    contrast: float = 0.0
    saturation: float = 0.0
    temperature: float = 0.0
    lut: str | None = None
    filter: str | None = None
    filter_amount: float = 1.0
    grade: Grade = field(default_factory=Grade)

    def is_neutral(self) -> bool:
        """True when the four sliders are untouched (the LUT, filter and wheels are separate)."""
        return self.exposure == 0.0 and self.contrast == 0.0 and self.saturation == 0.0 and self.temperature == 0.0

    def validate(self, path: str) -> None:
        for name in ("exposure", "contrast", "saturation", "temperature"):
            check_range(f"{path}.{name}", getattr(self, name), -1.0, 1.0)
        if self.filter is not None:
            check_choice(f"{path}.filter", self.filter, tuple(C.FILTERS))
        check_range(f"{path}.filter_amount", self.filter_amount, 0.0, 1.0)
        self.grade.validate(f"{path}.grade")


@dataclass
class Post:
    caption: str = ""
    hashtags: str = ""
    platform: str = "instagram"
    titles: dict[str, str] = field(default_factory=dict)

    def validate(self, path: str) -> None:
        check_choice(f"{path}.platform", self.platform, C.PLATFORMS)
        for key in self.titles:
            check_choice(f"{path}.titles", key, C.PLATFORMS)


@dataclass
class Project:
    schema: int = SCHEMA
    fps: int = C.DEFAULT_FPS
    tracks: list[Track] = field(default_factory=lambda: [Track(kind="main")])
    texts: list[Text] = field(default_factory=list)
    effects: list[Effect] = field(default_factory=list)
    captions: Captions = field(default_factory=Captions)
    music: Music = field(default_factory=Music)
    look: Look = field(default_factory=Look)
    post: Post = field(default_factory=Post)

    @property
    def clips(self) -> list[Clip]:
        """The main track's clips, in order."""
        return self.tracks[0].items

    def overlay_clips(self) -> list[Clip]:
        """Every overlay clip, lowest track first, each track's clips by start: the order they draw in."""
        out: list[Clip] = []
        for track in self.tracks[1:]:
            out.extend(sorted(track.items, key=lambda c: c.place.start))
        return out

    def validate(self) -> None:
        if self.schema != SCHEMA:
            raise ValidationError("schema", f"must be {SCHEMA}")
        check_choice("fps", self.fps, C.FPS_CHOICES)
        if not self.tracks or self.tracks[0].kind != "main":
            raise ValidationError("tracks", "track 0 must be the main track")
        seen: set[str] = set()

        def unique(item_id: str, path: str) -> None:
            if item_id in seen:
                raise ValidationError(path, f"id {item_id} is used twice")
            seen.add(item_id)

        for ti, track in enumerate(self.tracks):
            tp = f"tracks[{ti}]"
            check_choice(f"{tp}.kind", track.kind, ("main",) if ti == 0 else ("overlay",))
            unique(track.id, tp)
            for ci, clip in enumerate(track.items):
                cp = f"{tp}.items[{ci}]"
                unique(clip.id, cp)
                clip.validate(cp)
                if ti == 0 and clip.place is not None:
                    raise ValidationError(f"{cp}.place", "clips on the main track have no placement")
                if ti > 0:
                    if clip.place is None:
                        raise ValidationError(f"{cp}.place", "overlay clips need a placement")
                    if clip.transition or clip.body or clip.motion != "none" or not clip.grade.is_neutral():
                        raise ValidationError(
                            cp, "transitions, body effects, photo motion and color wheels only apply on the main track")
            if ti > 0:
                spans = sorted((c.place.start, c.place.start + c.duration) for c in track.items)
                for (_, e1), (s2, _) in zip(spans, spans[1:]):
                    if s2 < e1 - 1e-6:
                        raise ValidationError(tp, f"clips overlap at {s2:g} s")
        for i, t in enumerate(self.texts):
            unique(t.id, f"texts[{i}]")
            t.validate(f"texts[{i}]")
        for i, e in enumerate(self.effects):
            unique(e.id, f"effects[{i}]")
            e.validate(f"effects[{i}]")
        self.captions.validate("captions")
        self.music.validate("music")
        self.look.validate("look")
        self.post.validate("post")


def to_dict(obj) -> typing.Any:
    """JSON-ready plain data."""
    if is_dataclass(obj):
        return {_RENAMES.get(f.name, f.name): to_dict(getattr(obj, f.name)) for f in fields(obj)}
    if isinstance(obj, list):
        return [to_dict(v) for v in obj]
    if isinstance(obj, dict):
        return {k: to_dict(v) for k, v in obj.items()}
    return obj


def from_dict(cls, data, path: str = ""):
    return convert(cls, data, path or cls.__name__.lower())


def convert(hint, value, path: str):
    """Turn plain JSON data into the type `hint` names, checking types on the way."""
    origin = typing.get_origin(hint)
    if origin in (types.UnionType, typing.Union):
        args = typing.get_args(hint)
        if value is None and type(None) in args:
            return None
        inner = [a for a in args if a is not type(None)]
        return convert(inner[0], value, path)
    if origin is list:
        if not isinstance(value, list):
            raise ValidationError(path, "must be a list")
        (item,) = typing.get_args(hint)
        return [convert(item, v, f"{path}[{i}]") for i, v in enumerate(value)]
    if origin is dict:
        if not isinstance(value, dict):
            raise ValidationError(path, "must be an object")
        _, value_type = typing.get_args(hint)
        return {str(k): convert(value_type, v, f"{path}.{k}") for k, v in value.items()}
    if is_dataclass(hint):
        if not isinstance(value, dict):
            raise ValidationError(path, "must be an object")
        hints = typing.get_type_hints(hint)
        names = {f.name for f in fields(hint)}
        kwargs = {}
        for key, v in value.items():
            name = _UNRENAMES.get(key, key)
            if name not in names:
                raise ValidationError(f"{path}.{key}", "unknown field")
            kwargs[name] = convert(hints[name], v, f"{path}.{key}")
        try:
            return hint(**kwargs)
        except TypeError as e:
            raise ValidationError(path, f"is missing a required field ({e})") from None
    if hint is float:
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            raise ValidationError(path, f"must be a number, got {value!r}")
        return float(value)
    if hint is int:
        if isinstance(value, float) and value.is_integer():
            return int(value)
        if isinstance(value, bool) or not isinstance(value, int):
            raise ValidationError(path, f"must be a whole number, got {value!r}")
        return value
    if hint is bool:
        if not isinstance(value, bool):
            raise ValidationError(path, f"must be true or false, got {value!r}")
        return value
    if hint is str:
        if not isinstance(value, str):
            raise ValidationError(path, f"must be text, got {value!r}")
        return value
    raise TypeError(f"unsupported type {hint!r} at {path}")


def field_type(cls, name: str):
    """The resolved type of one dataclass field."""
    return typing.get_type_hints(cls)[name]
```

- [ ] **Step 4: Run the tests to verify they pass**

Run: `uv run pytest tests/test_model.py -v`
Expected: 12 passed

- [ ] **Step 5: Commit**

```bash
git add -A
git commit -m "Add the project model with JSON conversion and validation

Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```

---

### Task 4: Reading and writing `.reel` files

**Files:**
- Create: `reelcut/core/projectfile.py`
- Test: `tests/test_projectfile.py`

**Interfaces:**
- Consumes: `model.Project`, `model.from_dict`, `model.to_dict`, `model.ValidationError`.
- Produces: `load(path) -> Project` (paths absolute; raises `ValidationError` for non-JSON, wrong schema or invalid content, and the message for an old C++ file says to run `reelcut import`); `save(project, path) -> None` (validates, atomic); `dumps(project, base_dir) -> str`; `is_old_format(data: dict) -> bool`.

- [ ] **Step 1: Write the failing tests**

`tests/test_projectfile.py`:
```python
import json
import os

import pytest

from reelcut.core import projectfile
from reelcut.core.model import Clip, Project, ValidationError


def test_save_writes_relative_paths_and_load_restores_absolute(tmp_path):
    media = tmp_path / "media"
    media.mkdir()
    clip_path = str(media / "a.mp4")
    p = Project()
    p.clips.append(Clip(clip_path, out=2.0, source_duration=5.0))
    p.music.path = str(media / "song.m4a")
    target = tmp_path / "proj" / "my.reel"
    target.parent.mkdir()
    projectfile.save(p, target)
    data = json.loads(target.read_text())
    assert data["schema"] == 1
    assert data["tracks"][0]["items"][0]["path"] == os.path.join("..", "media", "a.mp4")
    assert data["music"]["path"] == os.path.join("..", "media", "song.m4a")
    loaded = projectfile.load(target)
    assert loaded.clips[0].path == clip_path
    assert loaded.music.path == str(media / "song.m4a")


def test_far_away_paths_stay_absolute(tmp_path):
    p = Project()
    p.clips.append(Clip("/opt/x/y/z/w/clip.mp4", out=1.0))
    deep = tmp_path / "a" / "b" / "c" / "d"
    deep.mkdir(parents=True)
    projectfile.save(p, deep / "p.reel")
    data = json.loads((deep / "p.reel").read_text())
    assert data["tracks"][0]["items"][0]["path"] == "/opt/x/y/z/w/clip.mp4"


def test_save_leaves_no_temp_files_and_refuses_invalid(tmp_path):
    p = Project()
    p.clips.append(Clip("/a.mp4", out=1.0))
    projectfile.save(p, tmp_path / "p.reel")
    assert sorted(os.listdir(tmp_path)) == ["p.reel"]
    p.clips[0].speed = 9.0
    with pytest.raises(ValidationError):
        projectfile.save(p, tmp_path / "p.reel")
    assert projectfile.load(tmp_path / "p.reel").clips[0].speed == 1.0


def test_old_cpp_files_get_a_helpful_error(tmp_path):
    old = tmp_path / "old.reel"
    old.write_text(json.dumps({"version": 1, "clips": [], "layers": []}))
    with pytest.raises(ValidationError, match="reelcut import"):
        projectfile.load(old)


def test_not_json(tmp_path):
    bad = tmp_path / "bad.reel"
    bad.write_text("{nope")
    with pytest.raises(ValidationError, match="not valid JSON"):
        projectfile.load(bad)
```

- [ ] **Step 2: Run them to verify they fail**

Run: `uv run pytest tests/test_projectfile.py -v`
Expected: FAIL with `ImportError`

- [ ] **Step 3: Write the module**

`reelcut/core/projectfile.py`:
```python
"""Reading and writing .reel files: media paths relative to the file, atomic writes."""

from __future__ import annotations

import json
import os
import tempfile
from pathlib import Path

from .model import Project, ValidationError, from_dict, to_dict


def is_old_format(data: dict) -> bool:
    """A project saved by the C++ Reelcut."""
    return "schema" not in data and ("clips" in data or "version" in data)


def _absolute(value: str | None, base: Path) -> str | None:
    if not value or os.path.isabs(value):
        return value
    return os.path.normpath(base / value)


def _stored(value: str | None, base: Path) -> str | None:
    if not value:
        return value
    value = os.path.abspath(value)
    rel = os.path.relpath(value, base)
    return value if rel.split(os.sep).count("..") > 3 else rel


def load(path) -> Project:
    path = Path(path).resolve()
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as e:
        raise ValidationError(str(path), f"is not valid JSON ({e})") from None
    if not isinstance(data, dict):
        raise ValidationError(str(path), "is not a Reelcut project")
    if is_old_format(data):
        raise ValidationError(str(path), "is an old Reelcut project: convert it with `reelcut import`")
    if data.get("schema") != 1:
        raise ValidationError(str(path), f"has schema {data.get('schema')!r}; this Reelcut reads schema 1")
    project = from_dict(Project, data, "project")
    base = path.parent
    for track in project.tracks:
        for clip in track.items:
            clip.path = _absolute(clip.path, base)
    project.music.path = _absolute(project.music.path, base)
    project.look.lut = _absolute(project.look.lut, base)
    project.validate()
    return project


def dumps(project: Project, base_dir) -> str:
    base = Path(base_dir)
    data = to_dict(project)
    for track in data["tracks"]:
        for item in track["items"]:
            item["path"] = _stored(item["path"], base)
    data["music"]["path"] = _stored(data["music"]["path"], base)
    data["look"]["lut"] = _stored(data["look"]["lut"], base)
    return json.dumps(data, indent=1, ensure_ascii=False) + "\n"


def save(project: Project, path) -> None:
    project.validate()
    path = Path(path).resolve()
    text = dumps(project, path.parent)
    fd, tmp = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(text)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, path)
    except BaseException:
        if os.path.exists(tmp):
            os.unlink(tmp)
        raise
```

- [ ] **Step 4: Run the tests to verify they pass**

Run: `uv run pytest tests/test_projectfile.py -v`
Expected: 5 passed

- [ ] **Step 5: Commit**

```bash
git add -A
git commit -m "Load and save .reel files with relative paths and atomic writes

Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```

---

### Task 5: Timeline math

**Files:**
- Create: `reelcut/core/timeline.py`
- Test: `tests/test_timeline.py`

**Interfaces:**
- Consumes: `model.Clip`, `model.Project`, `constants.TRANSITIONS`.
- Produces: `overlap(clips: list[Clip], index: int) -> float`; `clip_starts(clips) -> list[float]` (length n+1, the last is the total); `duration(project) -> float`; `locate(clips, t: float) -> tuple[int, float] | None` (clip index, source seconds); `overlay_end(clip) -> float`.

- [ ] **Step 1: Write the failing tests**

`tests/test_timeline.py`:
```python
from reelcut.core import timeline
from reelcut.core.model import Clip, Project


def clips_with(transition=None, seconds=0.5):
    a = Clip("/a.mp4", out=2.0, source_duration=10.0, transition=transition, transition_seconds=seconds)
    b = Clip("/b.mp4", out=2.0, source_duration=10.0)
    return [a, b]


def test_cut_has_no_overlap():
    clips = clips_with()
    assert timeline.overlap(clips, 0) == 0.0
    assert timeline.clip_starts(clips) == [0.0, 2.0, 4.0]


def test_transition_overlaps_and_is_capped_at_half_the_shorter_clip():
    clips = clips_with("dissolve", 0.5)
    assert timeline.overlap(clips, 0) == 0.5
    assert timeline.clip_starts(clips) == [0.0, 1.5, 3.5]
    clips = clips_with("dissolve", 2.0)
    assert timeline.overlap(clips, 0) == 1.0


def test_last_clip_transition_is_ignored():
    clips = clips_with()
    clips[1].transition = "dissolve"
    assert timeline.overlap(clips, 1) == 0.0


def test_duration_and_locate_with_speed():
    p = Project()
    p.clips.append(Clip("/a.mp4", in_=1.0, out=5.0, speed=2.0, source_duration=10.0))
    p.clips.append(Clip("/b.mp4", out=3.0, source_duration=10.0))
    assert timeline.duration(p) == 5.0
    assert timeline.locate(p.clips, 1.0) == (0, 3.0)
    assert timeline.locate(p.clips, 2.5) == (1, 0.5)
    assert timeline.locate(p.clips, 99.0) == (1, 3.0)
    assert timeline.locate([], 1.0) is None
```

- [ ] **Step 2: Run them to verify they fail**

Run: `uv run pytest tests/test_timeline.py -v`
Expected: FAIL with `ImportError`

- [ ] **Step 3: Write the module**

`reelcut/core/timeline.py`:
```python
"""Where things sit in time. A port of Project::clipStarts/overlap/locate."""

from __future__ import annotations

from . import constants as C
from .model import Clip, Project


def overlap(clips: list[Clip], index: int) -> float:
    """Seconds clip `index` and the next one share during its transition."""
    if index < 0 or index + 1 >= len(clips):
        return 0.0
    a = clips[index]
    if not a.transition or a.transition not in C.TRANSITIONS:
        return 0.0
    limit = min(a.duration, clips[index + 1].duration) / 2.0
    return max(0.0, min(a.transition_seconds, limit))


def clip_starts(clips: list[Clip]) -> list[float]:
    """Each clip's start on the timeline, then the end of the last one."""
    starts: list[float] = []
    start = 0.0
    for i, clip in enumerate(clips):
        starts.append(start)
        start += clip.duration - overlap(clips, i)
    starts.append(start)
    return starts


def duration(project: Project) -> float:
    return clip_starts(project.clips)[-1]


def locate(clips: list[Clip], t: float) -> tuple[int, float] | None:
    """The clip showing at timeline time t and the source time in it.

    During a transition the outgoing clip owns the time. The last clip owns the
    very end, so the playhead can rest there.
    """
    starts = clip_starts(clips)
    for i, clip in enumerate(clips):
        if t < starts[i] + clip.duration or i == len(clips) - 1:
            local = min(max(t - starts[i], 0.0), clip.duration)
            return i, clip.in_ + local * clip.speed
    return None


def overlay_end(clip: Clip) -> float:
    return clip.place.start + clip.duration
```

- [ ] **Step 4: Run the tests to verify they pass**

Run: `uv run pytest tests/test_timeline.py -v`
Expected: 4 passed

- [ ] **Step 5: Commit**

```bash
git add -A
git commit -m "Add timeline math: overlaps, clip starts, duration, locate

Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```

---

### Task 6: Undoable edits

**Files:**
- Create: `reelcut/core/edits.py`
- Test: `tests/test_edits.py`

**Interfaces:**
- Consumes: `model` (`Project`, `Track`, `Clip`, `Text`, `Effect`, `ValidationError`, `to_dict`, `convert`, `field_type`).
- Produces:
  - `class EditError(ValueError)`
  - Collection names: `"tracks"`, `"track:<track id>"`, `"texts"`, `"effects"`. Singleton targets for `SetProps`: `"project"` (only `fps`), `"captions"`, `"music"`, `"look"`, `"post"`.
  - `class Command` with `apply(project) -> Command` (returns its exact inverse), `touched() -> set[str]`, `to_dict() -> dict`
  - `SetProps(id: str, props: dict)`, `Insert(collection: str, index: int, item: dict)`, `Remove(id: str)`, `Move(id: str, collection: str, index: int)`, `Batch(commands: list[Command])`
  - `command_from_dict(data: dict) -> Command` (ops `set`, `insert`, `remove`, `move`, `batch`)
  - `class History(project, limit=500)` with `.project`, `apply(command) -> set[str]` (validates and rolls back on `ValidationError`), `undo() -> bool`, `redo() -> bool`, `can_undo`, `can_redo`

- [ ] **Step 1: Write the failing tests**

`tests/test_edits.py`:
```python
import pytest

from reelcut.core.edits import (
    Batch, EditError, History, Insert, Move, Remove, SetProps, command_from_dict,
)
from reelcut.core.model import Clip, Project, Text, ValidationError, to_dict


def project() -> Project:
    p = Project()
    p.clips.append(Clip("/a.mp4", out=2.0, source_duration=5.0, id="clip_a"))
    p.clips.append(Clip("/b.mp4", out=2.0, source_duration=5.0, id="clip_b"))
    p.texts.append(Text(text="Hi", id="txt_1"))
    return p


def roundtrip(cmd):
    p = project()
    before = to_dict(p)
    inverse = cmd.apply(p)
    assert to_dict(p) != before
    inverse.apply(p)
    assert to_dict(p) == before


def test_every_primitive_inverts_exactly():
    roundtrip(SetProps("clip_a", {"speed": 2.0, "in": 0.5}))
    roundtrip(SetProps("look", {"grade": {"contrast": 1.5}}))
    roundtrip(SetProps("project", {"fps": 60}))
    roundtrip(Insert("texts", 0, {"text": "New", "id": "txt_new"}))
    roundtrip(Remove("clip_a"))


def test_move_within_main_track():
    p = project()
    cmd = Move("clip_b", f"track:{p.tracks[0].id}", 0)
    inverse = cmd.apply(p)
    assert [c.id for c in p.clips] == ["clip_b", "clip_a"]
    inverse.apply(p)
    assert [c.id for c in p.clips] == ["clip_a", "clip_b"]


def test_batch_rolls_back_when_a_step_fails():
    p = project()
    before = to_dict(p)
    with pytest.raises(EditError):
        Batch([SetProps("clip_a", {"speed": 2.0}), Remove("nope")]).apply(p)
    assert to_dict(p) == before


def test_unknown_or_readonly_fields_are_refused():
    p = project()
    with pytest.raises(EditError):
        SetProps("clip_a", {"colour": 1}).apply(p)
    with pytest.raises(EditError):
        SetProps("clip_a", {"id": "x"}).apply(p)
    with pytest.raises(EditError):
        SetProps("project", {"schema": 2}).apply(p)


def test_main_track_cannot_be_removed():
    p = project()
    with pytest.raises(EditError):
        Remove(p.tracks[0].id).apply(p)


def test_history_undo_redo_and_validation_rollback():
    h = History(project())
    start = to_dict(h.project)
    h.apply(SetProps("clip_a", {"speed": 2.0}))
    h.apply(Insert("texts", 1, {"text": "Two"}))
    after = to_dict(h.project)
    assert h.undo() and h.undo()
    assert to_dict(h.project) == start
    assert not h.undo()
    assert h.redo() and h.redo()
    assert to_dict(h.project) == after
    with pytest.raises(ValidationError):
        h.apply(SetProps("clip_a", {"speed": 9.0}))
    assert to_dict(h.project) == after
    assert h.can_undo and not h.can_redo


def test_redo_of_insert_keeps_the_same_id():
    h = History(project())
    h.apply(Insert("texts", 1, {"text": "Two"}))
    new_id = h.project.texts[1].id
    h.undo()
    h.redo()
    assert h.project.texts[1].id == new_id


def test_commands_round_trip_through_dicts():
    cmd = Batch([SetProps("clip_a", {"speed": 2.0}), Insert("texts", 0, {"text": "x"}),
                 Remove("txt_1"), Move("clip_b", "track:t", 0)])
    assert command_from_dict(cmd.to_dict()).to_dict() == cmd.to_dict()
    with pytest.raises(EditError):
        command_from_dict({"op": "explode"})
```

`test_move_within_main_track` covers Move separately, because track ids differ between `project()` calls and the shared `roundtrip` helper can't name the track.

- [ ] **Step 2: Run them to verify they fail**

Run: `uv run pytest tests/test_edits.py -v`
Expected: FAIL with `ImportError`

- [ ] **Step 3: Write the module**

`reelcut/core/edits.py`:
```python
"""Changes to a project as small commands that know how to undo themselves.

Four primitives cover every edit: SetProps, Insert, Remove and Move, plus Batch
to group them into one undo step. apply() changes the project in place and
returns the exact command that undoes it, so undo of an undo is a redo.
"""

from __future__ import annotations

from dataclasses import dataclass, fields

from .model import Clip, Effect, Project, Text, Track, ValidationError, convert, field_type, to_dict

SINGLETONS = ("captions", "music", "look", "post")
PROJECT_FIELDS = {"fps"}
READONLY = {"id", "items"}


class EditError(ValueError):
    pass


def collection(project: Project, name: str) -> tuple[list, type]:
    if name == "tracks":
        return project.tracks, Track
    if name == "texts":
        return project.texts, Text
    if name == "effects":
        return project.effects, Effect
    if isinstance(name, str) and name.startswith("track:"):
        track_id = name[len("track:"):]
        for track in project.tracks:
            if track.id == track_id:
                return track.items, Clip
        raise EditError(f"there is no track {track_id}")
    raise EditError(f"unknown collection {name!r}")


def locate(project: Project, item_id: str) -> tuple[str, list, int]:
    """(collection name, the list, index) of the item with this id."""
    for i, track in enumerate(project.tracks):
        if track.id == item_id:
            return "tracks", project.tracks, i
        for j, clip in enumerate(track.items):
            if clip.id == item_id:
                return f"track:{track.id}", track.items, j
    for name in ("texts", "effects"):
        items = getattr(project, name)
        for i, item in enumerate(items):
            if item.id == item_id:
                return name, items, i
    raise EditError(f"nothing has the id {item_id!r}")


def target(project: Project, item_id: str):
    if item_id == "project":
        return project
    if item_id in SINGLETONS:
        return getattr(project, item_id)
    _, items, i = locate(project, item_id)
    return items[i]


class Command:
    def apply(self, project: Project) -> "Command":
        raise NotImplementedError

    def touched(self) -> set[str]:
        raise NotImplementedError

    def to_dict(self) -> dict:
        raise NotImplementedError


@dataclass
class SetProps(Command):
    id: str
    props: dict

    def apply(self, project: Project) -> Command:
        obj = target(project, self.id)
        names = {f.name for f in fields(obj)}
        staged, old = {}, {}
        for key, value in self.props.items():
            name = "in_" if key == "in" else key
            editable = name in names and name not in READONLY and (obj is not project or name in PROJECT_FIELDS)
            if not editable:
                raise EditError(f"{self.id} has no editable field {key!r}")
            staged[name] = convert(field_type(type(obj), name), value, f"{self.id}.{key}")
            old[key] = to_dict(getattr(obj, name))
        for name, value in staged.items():
            setattr(obj, name, value)
        return SetProps(self.id, old)

    def touched(self) -> set[str]:
        return {self.id}

    def to_dict(self) -> dict:
        return {"op": "set", "id": self.id, "props": self.props}


@dataclass
class Insert(Command):
    collection: str
    index: int
    item: dict

    def apply(self, project: Project) -> Command:
        items, cls = collection(project, self.collection)
        if not 0 <= self.index <= len(items):
            raise EditError(f"index {self.index} is outside {self.collection} (0..{len(items)})")
        obj = convert(cls, self.item, self.collection)
        items.insert(self.index, obj)
        return Remove(obj.id)

    def touched(self) -> set[str]:
        return {self.collection} | ({self.item["id"]} if "id" in self.item else set())

    def to_dict(self) -> dict:
        return {"op": "insert", "collection": self.collection, "index": self.index, "item": self.item}


@dataclass
class Remove(Command):
    id: str

    def apply(self, project: Project) -> Command:
        if self.id == project.tracks[0].id:
            raise EditError("the main track can't be removed")
        name, items, i = locate(project, self.id)
        obj = items.pop(i)
        return Insert(name, i, to_dict(obj))

    def touched(self) -> set[str]:
        return {self.id}

    def to_dict(self) -> dict:
        return {"op": "remove", "id": self.id}


@dataclass
class Move(Command):
    id: str
    collection: str
    index: int

    def apply(self, project: Project) -> Command:
        if self.id == project.tracks[0].id or (self.collection == "tracks" and self.index == 0):
            raise EditError("the main track stays first")
        name, items, i = locate(project, self.id)
        dest, cls = collection(project, self.collection)
        if not isinstance(items[i], cls):
            raise EditError(f"a {type(items[i]).__name__} can't go into {self.collection}")
        obj = items.pop(i)
        if not 0 <= self.index <= len(dest):
            items.insert(i, obj)
            raise EditError(f"index {self.index} is outside {self.collection} (0..{len(dest)})")
        dest.insert(self.index, obj)
        return Move(self.id, name, i)

    def touched(self) -> set[str]:
        return {self.id, self.collection}

    def to_dict(self) -> dict:
        return {"op": "move", "id": self.id, "collection": self.collection, "index": self.index}


@dataclass
class Batch(Command):
    commands: list[Command]

    def apply(self, project: Project) -> Command:
        done: list[Command] = []
        try:
            for command in self.commands:
                done.append(command.apply(project))
        except Exception:
            for inverse in reversed(done):
                inverse.apply(project)
            raise
        return Batch(list(reversed(done)))

    def touched(self) -> set[str]:
        out: set[str] = set()
        for command in self.commands:
            out |= command.touched()
        return out

    def to_dict(self) -> dict:
        return {"op": "batch", "commands": [c.to_dict() for c in self.commands]}


def command_from_dict(data: dict) -> Command:
    try:
        op = data["op"]
        if op == "set":
            return SetProps(str(data["id"]), dict(data["props"]))
        if op == "insert":
            return Insert(str(data["collection"]), int(data["index"]), dict(data["item"]))
        if op == "remove":
            return Remove(str(data["id"]))
        if op == "move":
            return Move(str(data["id"]), str(data["collection"]), int(data["index"]))
        if op == "batch":
            return Batch([command_from_dict(c) for c in data["commands"]])
    except (KeyError, TypeError, ValueError) as e:
        raise EditError(f"malformed command {data!r}: {e}") from None
    raise EditError(f"unknown op {data.get('op')!r}")


class History:
    """One project and its undo/redo stacks."""

    def __init__(self, project: Project, limit: int = 500):
        self.project = project
        self.limit = limit
        self._undo: list[Command] = []
        self._redo: list[Command] = []

    @property
    def can_undo(self) -> bool:
        return bool(self._undo)

    @property
    def can_redo(self) -> bool:
        return bool(self._redo)

    def apply(self, command: Command) -> set[str]:
        inverse = command.apply(self.project)
        try:
            self.project.validate()
        except ValidationError:
            inverse.apply(self.project)
            raise
        self._undo.append(inverse)
        del self._undo[:-self.limit]
        self._redo.clear()
        return command.touched()

    def undo(self) -> bool:
        if not self._undo:
            return False
        self._redo.append(self._undo.pop().apply(self.project))
        return True

    def redo(self) -> bool:
        if not self._redo:
            return False
        self._undo.append(self._redo.pop().apply(self.project))
        return True
```

- [ ] **Step 4: Run the tests to verify they pass**

Run: `uv run pytest tests/test_edits.py -v`
Expected: 8 passed

- [ ] **Step 5: Commit**

```bash
git add -A
git commit -m "Add undoable edit commands and history

Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```

---

### Task 7: High-level edit operations

**Files:**
- Create: `reelcut/core/ops.py`
- Test: `tests/test_ops.py`

**Interfaces:**
- Consumes: `edits` (`Batch`, `Insert`, `Remove`, `Move`, `SetProps`, `EditError`), `timeline`, `model`, `ids.new_id`, `constants`.
- Produces (each returns a `Command` to pass to `History.apply`; none mutate the project):
  - `add_clips(project, clips: list[Clip], index: int | None = None) -> Batch`
  - `split(project, t: float) -> Batch` (raises `EditError` near an edge)
  - `trim(project, clip_id, in_: float | None = None, out: float | None = None) -> SetProps`
  - `cut_ranges(project, clip_id, ranges: list[tuple[float, float]]) -> Batch` (source-second ranges to keep; only the last piece keeps the transition)
  - `move_clip(project, clip_id, index) -> Move`
  - `add_text(project, text: str, start: float, end: float | None = None, **props) -> Insert`
  - `add_effect(project, kind: str, start: float, end: float | None = None, **props) -> Insert`
  - `add_overlay(project, clip: Clip, start: float, x=0.5, y=0.5, scale=1.0, track_id: str | None = None) -> Command`
  - `remove(item_id) -> Remove`; `set_props(item_id, **props) -> SetProps`

- [ ] **Step 1: Write the failing tests**

`tests/test_ops.py`:
```python
import pytest

from reelcut.core import ops, timeline
from reelcut.core.edits import EditError, History
from reelcut.core.model import Clip, Project


def history() -> History:
    p = Project()
    p.clips.append(Clip("/a.mp4", out=4.0, source_duration=10.0, transition="dissolve", id="clip_a"))
    p.clips.append(Clip("/b.mp4", out=4.0, source_duration=10.0, id="clip_b"))
    return History(p)


def test_split_moves_the_transition_to_the_second_piece():
    h = history()
    h.apply(ops.split(h.project, 1.0))
    a1, a2, b = h.project.clips
    assert (a1.in_, a1.out, a1.transition) == (0.0, 1.0, None)
    assert (a2.in_, a2.out, a2.transition) == (1.0, 4.0, "dissolve")
    assert a2.id != a1.id
    h.undo()
    assert [c.id for c in h.project.clips] == ["clip_a", "clip_b"]


def test_split_refuses_the_edge():
    h = history()
    with pytest.raises(EditError):
        ops.split(h.project, 0.001)


def test_trim_and_validation():
    h = history()
    h.apply(ops.trim(h.project, "clip_b", in_=1.0, out=3.0))
    assert h.project.clips[1].duration == 2.0


def test_cut_ranges_keeps_pieces_in_order():
    h = history()
    h.apply(ops.cut_ranges(h.project, "clip_a", [(0.0, 1.0), (2.0, 3.5)]))
    pieces = h.project.clips[:2]
    assert [(c.in_, c.out) for c in pieces] == [(0.0, 1.0), (2.0, 3.5)]
    assert pieces[0].transition is None and pieces[1].transition == "dissolve"
    assert h.project.clips[2].id == "clip_b"


def test_add_text_default_end_and_add_effect():
    h = history()
    h.apply(ops.add_text(h.project, "Hook", 0.5))
    assert h.project.texts[0].end == pytest.approx(3.5)
    h.apply(ops.add_effect(h.project, "shake", 1.0, intensity=0.9))
    assert h.project.effects[0].end == pytest.approx(2.5)
    assert h.project.effects[0].intensity == 0.9


def test_add_overlay_reuses_a_free_track_or_makes_one():
    h = history()
    h.apply(ops.add_overlay(h.project, Clip("/c.mp4", out=2.0, source_duration=5.0), start=0.0, scale=0.5))
    h.apply(ops.add_overlay(h.project, Clip("/c.mp4", out=2.0, source_duration=5.0), start=3.0))
    assert len(h.project.tracks) == 2 and len(h.project.tracks[1].items) == 2
    h.apply(ops.add_overlay(h.project, Clip("/c.mp4", out=2.0, source_duration=5.0), start=1.0))
    assert len(h.project.tracks) == 3
    assert timeline.overlay_end(h.project.tracks[2].items[0]) == 3.0


def test_move_and_remove():
    h = history()
    h.apply(ops.move_clip(h.project, "clip_b", 0))
    assert h.project.clips[0].id == "clip_b"
    h.apply(ops.remove("clip_b"))
    assert [c.id for c in h.project.clips] == ["clip_a"]
```

- [ ] **Step 2: Run them to verify they fail**

Run: `uv run pytest tests/test_ops.py -v`
Expected: FAIL with `ImportError`

- [ ] **Step 3: Write the module**

`reelcut/core/ops.py`:
```python
"""The edits people make, built from the primitives in edits.py.

Each function looks at the project and returns a Command; History.apply runs it.
"""

from __future__ import annotations

from . import constants as C
from . import timeline
from .edits import Batch, Command, EditError, Insert, Move, Remove, SetProps, locate
from .ids import new_id
from .model import Clip, Effect, Placement, Project, Text, Track, to_dict


def _main(project: Project) -> str:
    return f"track:{project.tracks[0].id}"


def add_clips(project: Project, clips: list[Clip], index: int | None = None) -> Batch:
    at = len(project.clips) if index is None else index
    return Batch([Insert(_main(project), at + k, to_dict(c)) for k, c in enumerate(clips)])


def split(project: Project, t: float) -> Batch:
    found = timeline.locate(project.clips, t)
    if found is None:
        raise EditError("there is no clip to split")
    i, source = found
    clip = project.clips[i]
    if source - clip.in_ < C.MIN_CLIP_SECONDS or clip.out - source < C.MIN_CLIP_SECONDS:
        raise EditError("too close to the clip's edge to split")
    second = to_dict(clip)
    second["id"] = new_id("clip")
    second["in"] = source
    # The transition belongs to the clip's end, which is now the second piece.
    return Batch([SetProps(clip.id, {"out": source, "transition": None}), Insert(_main(project), i + 1, second)])


def trim(project: Project, clip_id: str, in_: float | None = None, out: float | None = None) -> SetProps:
    props = {}
    if in_ is not None:
        props["in"] = in_
    if out is not None:
        props["out"] = out
    if not props:
        raise EditError("trim needs in or out")
    return SetProps(clip_id, props)


def cut_ranges(project: Project, clip_id: str, ranges: list[tuple[float, float]]) -> Batch:
    name, items, index = locate(project, clip_id)
    clip = items[index]
    pieces = []
    for lo, hi in ranges:
        a, b = max(clip.in_, lo), min(clip.out, hi)
        if b - a >= C.MIN_CLIP_SECONDS:
            piece = to_dict(clip)
            piece.update({"id": new_id("clip"), "in": a, "out": b, "transition": None})
            pieces.append(piece)
    if not pieces:
        raise EditError("nothing of the clip would be left")
    pieces[-1]["transition"] = clip.transition
    return Batch([Remove(clip_id)] + [Insert(name, index + k, p) for k, p in enumerate(pieces)])


def move_clip(project: Project, clip_id: str, index: int) -> Move:
    return Move(clip_id, _main(project), index)


def add_text(project: Project, text: str, start: float, end: float | None = None, **props) -> Insert:
    if end is None:
        end = min(start + 3.0, max(timeline.duration(project), start + 1.0))
    item = to_dict(Text(text=text, start=start, end=end))
    item.update(props)
    return Insert("texts", len(project.texts), item)


def add_effect(project: Project, kind: str, start: float, end: float | None = None, **props) -> Insert:
    item = to_dict(Effect(kind=kind, start=start, end=start + C.EFFECT_DEFAULT_SECONDS if end is None else end))
    item.update(props)
    return Insert("effects", len(project.effects), item)


def _fits(track: Track, start: float, end: float) -> bool:
    return all(end <= c.place.start + 1e-6 or start >= timeline.overlay_end(c) - 1e-6 for c in track.items)


def add_overlay(project: Project, clip: Clip, start: float, x: float = 0.5, y: float = 0.5,
                scale: float = 1.0, track_id: str | None = None) -> Command:
    item = to_dict(clip)
    item.update({"place": to_dict(Placement(start=start, scale=scale, x=x, y=y)), "transition": None,
                 "body": None, "motion": "none"})
    end = start + clip.duration
    for track in project.tracks[1:]:
        if (track_id is None or track.id == track_id) and _fits(track, start, end):
            return Insert(f"track:{track.id}", len(track.items), item)
    if track_id is not None:
        raise EditError(f"the clip doesn't fit on track {track_id} at {start:g} s")
    track = to_dict(Track(kind="overlay"))
    track["items"] = [item]
    return Insert("tracks", len(project.tracks), track)


def remove(item_id: str) -> Remove:
    return Remove(item_id)


def set_props(item_id: str, **props) -> SetProps:
    return SetProps(item_id, props)
```

- [ ] **Step 4: Run the tests to verify they pass**

Run: `uv run pytest tests/test_ops.py -v`
Expected: 7 passed

- [ ] **Step 5: Commit**

```bash
git add -A
git commit -m "Add high-level edit operations (split, trim, cut ranges, text, effects, overlays)

Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```

---

### Task 8: Looks as 3D LUTs

**Files:**
- Create: `reelcut/core/render/looks.py`
- Test: `tests/test_looks.py`

**Interfaces:**
- Consumes: `constants.FILTERS`, `model.Grade`.
- Produces: `FILTER_GRADES: dict[str, FilterGrade]`; `filter_apply(look_id, rgb: np.ndarray, amount=1.0) -> np.ndarray`; `filter_cube(look_id, amount, size=33) -> str`; `grade_apply(grade, rgb) -> np.ndarray`; `grade_cube(grade, size=33) -> str`. `rgb` arrays are shape (N, 3), floats in 0..1. Cube text lists red fastest, then green, then blue, six decimals per value.

- [ ] **Step 1: Write the failing tests**

`tests/test_looks.py`:
```python
import numpy as np
import pytest

from reelcut.core import constants as C
from reelcut.core.model import Grade, Wheel
from reelcut.core.render import looks


def cube_values(text):
    lines = text.strip().splitlines()
    assert lines[0].startswith("TITLE ")
    assert lines[1] == "LUT_3D_SIZE 33"
    return np.array([[float(v) for v in line.split()] for line in lines[2:]])


def test_every_filter_id_has_a_grade():
    assert set(looks.FILTER_GRADES) == set(C.FILTERS)


def test_neutral_grade_cube_is_identity_and_red_runs_fastest():
    values = cube_values(looks.grade_cube(Grade()))
    assert values.shape == (33 ** 3, 3)
    assert values[1] == pytest.approx([1 / 32, 0, 0])
    assert values[33] == pytest.approx([0, 1 / 32, 0])
    assert values[33 * 33] == pytest.approx([0, 0, 1 / 32])
    assert values[-1] == pytest.approx([1, 1, 1])


def test_filter_amount_zero_is_identity():
    values = cube_values(looks.filter_cube("punch", 0.0))
    grid = cube_values(looks.grade_cube(Grade()))
    assert np.allclose(values, grid, atol=1e-6)


def test_mono_filters_are_grey():
    out = looks.filter_apply("silver", np.array([[0.9, 0.2, 0.1], [0.1, 0.5, 0.8]]))
    assert np.allclose(out[:, 0], out[:, 1]) and np.allclose(out[:, 1], out[:, 2])


def test_warm_wheel_pushes_red_up_and_blue_down():
    g = Grade(temperature=1.0)
    r, _, b = looks.grade_apply(g, np.array([[0.5, 0.5, 0.5]]))[0]
    assert r > 0.5 > b


def test_lift_wheel_balance_matches_the_cpp_hue_wheel():
    # Puck straight up is red in the C++ app (angle 90 degrees = hue 0).
    g = Grade(lift=Wheel(x=0.0, y=1.0))
    r, gr, b = looks.grade_apply(g, np.array([[0.2, 0.2, 0.2]]))[0]
    assert r > gr and r > b
```

- [ ] **Step 2: Run them to verify they fail**

Run: `uv run pytest tests/test_looks.py -v`
Expected: FAIL with `ImportError`

- [ ] **Step 3: Write the module**

`reelcut/core/render/looks.py`:
```python
"""The filter library and the color wheels, each baked into a .cube 3D LUT.

Ports of the C++ app's src/filters.cpp and src/colorgrade.cpp, vectorized.
"""

from __future__ import annotations

import io
import math
from dataclasses import dataclass

import numpy as np

from .. import constants as C
from ..model import Grade, Wheel

_LUMA = np.array([0.2126, 0.7152, 0.0722])


@dataclass(frozen=True)
class FilterGrade:
    contrast: float = 0.0
    lift: tuple = (0.0, 0.0, 0.0)
    gamma: tuple = (1.0, 1.0, 1.0)
    gain: tuple = (1.0, 1.0, 1.0)
    shadow_tint: tuple = (0.0, 0.0, 0.0)
    highlight_tint: tuple = (0.0, 0.0, 0.0)
    saturation: float = 1.0
    mono: float = 0.0
    mono_tint: tuple = (1.0, 1.0, 1.0)
    fade: float = 0.0


FILTER_GRADES: dict[str, FilterGrade] = {
    "daylight": FilterGrade(gamma=(1.05, 1.05, 1.05), gain=(1.03, 1.03, 1.03), contrast=0.15, saturation=1.08),
    "golden-hour": FilterGrade(lift=(0.02, 0.01, 0), gamma=(1.04, 1.0, 0.94), gain=(1.06, 1.0, 0.88),
                               highlight_tint=(0.06, 0.03, -0.02), contrast=0.1, saturation=1.05),
    "harbor": FilterGrade(shadow_tint=(-0.05, 0.02, 0.06), highlight_tint=(0.06, 0.02, -0.04),
                          contrast=0.2, saturation=1.1),
    "faded-print": FilterGrade(lift=(0.02, 0.02, 0.03), gain=(0.97, 0.97, 0.95), fade=0.12,
                               saturation=0.75, contrast=-0.1),
    "silver": FilterGrade(mono=1.0, contrast=0.35),
    "charcoal": FilterGrade(mono=1.0, fade=0.1, contrast=-0.05),
    "sepia-ink": FilterGrade(mono=1.0, mono_tint=(1.08, 0.94, 0.74), contrast=0.1, fade=0.04),
    "night-city": FilterGrade(lift=(0, 0, 0.03), gamma=(0.95, 0.98, 1.08), gain=(1.0, 0.96, 1.04),
                              shadow_tint=(-0.02, 0, 0.08), highlight_tint=(0.05, -0.02, 0.04),
                              contrast=0.25, saturation=1.15),
    "mint": FilterGrade(lift=(0, 0.02, 0.01), gamma=(0.98, 1.04, 1.0), gain=(0.96, 1.02, 1.0),
                        highlight_tint=(-0.02, 0.03, 0.01), saturation=0.95),
    "rosewater": FilterGrade(lift=(0.02, 0.01, 0.02), gamma=(1.04, 1.0, 1.02), gain=(1.03, 0.98, 1.0),
                             highlight_tint=(0.05, 0, 0.03), fade=0.04, saturation=0.95),
    "desert": FilterGrade(lift=(0.02, 0.01, 0), gamma=(1.06, 1.0, 0.92), gain=(1.04, 0.98, 0.86),
                          contrast=0.15, saturation=0.9, shadow_tint=(0.03, 0.01, -0.02)),
    "arctic": FilterGrade(lift=(0, 0.01, 0.03), gamma=(0.96, 1.0, 1.06), gain=(0.94, 1.0, 1.06),
                          saturation=0.85, contrast=0.05, highlight_tint=(-0.03, 0, 0.04)),
    "moss": FilterGrade(lift=(0, 0.01, 0), gamma=(0.96, 1.05, 0.98), gain=(0.95, 1.0, 0.94),
                        shadow_tint=(-0.02, 0.03, 0), saturation=0.95, contrast=0.15),
    "copper": FilterGrade(lift=(0, 0.01, 0.02), gamma=(1.05, 1.0, 0.95), gain=(1.08, 0.98, 0.9),
                          shadow_tint=(-0.04, 0.02, 0.05), highlight_tint=(0.08, 0.03, -0.04),
                          contrast=0.3, saturation=1.0),
    "overcast": FilterGrade(contrast=-0.2, saturation=0.7, fade=0.05),
    "punch": FilterGrade(contrast=0.4, saturation=1.35),
    "lavender-haze": FilterGrade(lift=(0.03, 0.01, 0.04), gamma=(1.02, 0.98, 1.04), gain=(1.0, 0.96, 1.02),
                                 fade=0.08, highlight_tint=(0.03, -0.01, 0.05), saturation=0.9),
    "cross-process": FilterGrade(lift=(0, 0, 0.06), gamma=(0.92, 1.05, 1.15), gain=(1.04, 1.05, 0.88),
                                 contrast=0.3, saturation=1.2),
    "bleach-bypass": FilterGrade(contrast=0.45, saturation=0.45),
    "cozy": FilterGrade(lift=(0.01, 0.005, 0), gamma=(1.03, 1.0, 0.97), gain=(1.02, 0.99, 0.95),
                        fade=0.03, contrast=0.08, shadow_tint=(0.02, 0.01, 0)),
}


def _luma(c: np.ndarray) -> np.ndarray:
    return (c @ _LUMA)[:, None]


def _filter_grade(g: FilterGrade, rgb: np.ndarray) -> np.ndarray:
    x = rgb
    s = np.clip(x, 0, 1)
    s = s * s * (3 - 2 * s)
    c = np.clip(x + (s - x) * g.contrast * 2.0, 0, 1)
    lift, gamma, gain = np.array(g.lift), np.array(g.gamma), np.array(g.gain)
    y = np.clip(gain * (c + lift * (1 - c)), 0, 1)
    c = y ** (1.0 / np.where(gamma > 0.05, gamma, 0.05))
    l = _luma(c)
    c = c + np.array(g.shadow_tint) * (1 - l) ** 2 + np.array(g.highlight_tint) * l ** 2
    l2 = _luma(c)
    c = l2 + (c - l2) * g.saturation
    toned = l2 * np.array(g.mono_tint)
    c = c + (toned - c) * g.mono
    return g.fade + np.clip(c, 0, 1) * (1 - g.fade)


def filter_apply(look_id: str, rgb: np.ndarray, amount: float = 1.0) -> np.ndarray:
    graded = _filter_grade(FILTER_GRADES[look_id], rgb)
    return rgb + (graded - rgb) * min(max(amount, 0.0), 1.0)


def _hue_color(h: float) -> tuple[float, float, float]:
    h = ((h % 360.0) + 360.0) % 360.0 / 60.0
    x = 1.0 - abs(h % 2.0 - 1.0)
    return [(1, x, 0), (x, 1, 0), (0, 1, x), (0, x, 1), (x, 0, 1), (1, 0, x)][min(int(h), 5)]


def _balance(w: Wheel) -> np.ndarray:
    r = math.hypot(w.x, w.y)
    if r == 0.0:
        return np.zeros(3)
    # Red at the top of the wheel: angle 90 degrees is hue 0.
    c = np.array(_hue_color(90.0 - math.degrees(math.atan2(w.y, w.x))))
    return r * (c - c.mean())


def grade_apply(g: Grade, rgb: np.ndarray) -> np.ndarray:
    bl, bg, bn, bo = (_balance(w) for w in (g.lift, g.gamma, g.gain, g.offset))
    lift = 0.5 * g.lift.master + 0.35 * bl
    gexp = np.exp(-1.2 * (0.8 * g.gamma.master + 0.35 * bg))
    gain = 1.0 + g.gain.master + 0.5 * bn
    off = 0.25 * g.offset.master + 0.2 * bo
    wb = np.array([1.0 + 0.2 * g.temperature, 1.0 - 0.2 * g.tint, 1.0 - 0.2 * g.temperature])
    x = rgb * wb + off
    x = lift + x * (1.0 - lift)
    x = x * gain
    x = np.maximum(x, 0.0) ** gexp
    v = (x - g.pivot) * g.contrast + g.pivot
    hue = math.radians(g.hue)
    if hue != 0.0:
        k, cs, sn = 1 / math.sqrt(3), math.cos(hue), math.sin(hue)
        dot = v.sum(axis=1, keepdims=True) * k
        cross = k * np.stack([v[:, 2] - v[:, 1], v[:, 0] - v[:, 2], v[:, 1] - v[:, 0]], axis=1)
        v = v * cs + cross * sn + k * dot * (1 - cs)
    y = _luma(v)
    return np.clip(y + (v - y) * g.saturation, 0.0, 1.0)


def _grid(size: int) -> np.ndarray:
    v = np.arange(size) / (size - 1)
    b, g, r = np.meshgrid(v, v, v, indexing="ij")
    return np.stack([r.ravel(), g.ravel(), b.ravel()], axis=1)


def _cube(title: str, values: np.ndarray, size: int) -> str:
    out = io.StringIO()
    out.write(f'TITLE "{title}"\nLUT_3D_SIZE {size}\n')
    np.savetxt(out, values, fmt="%.6f")
    return out.getvalue()


def filter_cube(look_id: str, amount: float, size: int = 33) -> str:
    return _cube(f"Reelcut {C.FILTERS[look_id]}", filter_apply(look_id, _grid(size), amount), size)


def grade_cube(grade: Grade, size: int = 33) -> str:
    return _cube("Reelcut color wheels", grade_apply(grade, _grid(size)), size)
```

- [ ] **Step 4: Run the tests to verify they pass**

Run: `uv run pytest tests/test_looks.py -v`
Expected: 6 passed

- [ ] **Step 5: Commit**

```bash
git add -A
git commit -m "Port the filter library and color wheels to numpy LUT generation

Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```

---

### Task 9: Fonts and the ASS subtitle document

**Files:**
- Create: `reelcut/core/render/util.py`, `reelcut/core/render/fonts.py`, `reelcut/core/render/ass.py`
- Test: `tests/test_ass.py`

**Interfaces:**
- Consumes: `model` (`Project`, `Text`, `Word`, `parse_color`), `constants`.
- Produces:
  - `util.num(value: float, decimals=3) -> str` (fixed, trailing zeros removed, never "-0"); `util.qround(x) -> int` (half away from zero, like Qt's qRound); `util.even(value) -> int` (ceil, then up to even)
  - `fonts.font_file(family, bold=False, italic=False) -> str`; `fonts.load(family, bold, italic, pixel_size) -> ImageFont.FreeTypeFont`; `fonts.sized_like_preview(family, bold, italic, size) -> FreeTypeFont`; `fonts.text_width(font, text, spacing=0.0) -> float`; `fonts.wrap(text, font, width, spacing=0.0) -> list[str]`
  - `ass.ass_time(seconds) -> str`; `ass.escape(text) -> str`; `ass.group_lines(words, max_words=3, max_chars=18, max_gap=0.6) -> list[CaptionLine]`; `ass.document(project, accent: str) -> str`

- [ ] **Step 1: Write the failing tests**

`tests/test_ass.py`:
```python
from reelcut.core.model import Project, Text, Word
from reelcut.core.render import ass, fonts
from reelcut.core.render.util import even, num, qround


def test_num_qround_even():
    assert num(1.5) == "1.5" and num(2.0) == "2" and num(-0.0001) == "0" and num(0.33333) == "0.333"
    assert num(1.23456, 4) == "1.2346"
    assert qround(2.5) == 3 and qround(-2.5) == -3 and qround(2.4) == 2
    assert even(1079.2) == 1080 and even(1081) == 1082


def test_ass_time_and_escape():
    assert ass.ass_time(0) == "0:00:00.00"
    assert ass.ass_time(3723.456) == "1:02:03.46"
    assert ass.escape("a{b}\\c\nd") == "a(b)⧵c\\Nd"


def test_group_lines_breaks_on_count_chars_and_pauses():
    words = [Word("one", 0.0, 0.3), Word("two", 0.3, 0.6), Word("three", 0.6, 0.9),
             Word("four", 0.9, 1.2), Word("later", 3.0, 3.4)]
    lines = ass.group_lines(words)
    assert [l.text for l in lines] == ["one two three", "four", "later"]
    assert lines[0].end == 0.9  # held until the next line starts
    assert lines[1].end == 1.2  # a real pause: not held


def test_highlight_captions_light_one_word_each():
    p = Project()
    p.captions.words = [Word("hi", 0.0, 0.5), Word("you", 0.5, 1.0)]
    doc = ass.document(p, "#FFD60A")
    events = [l for l in doc.splitlines() if l.startswith("Dialogue:")]
    assert len(events) == 2
    assert "{\\c&H0AD6FF&}HI{\\c&HFFFFFF&} YOU" in events[0]
    assert events[0].startswith("Dialogue: 0,0:00:00.00,0:00:00.50,Caption,")
    assert "PlayResX: 1080" in doc and "PlayResY: 1920" in doc


def test_plain_text_tags():
    p = Project()
    p.texts.append(Text(text="Big hook", start=1.0, end=3.0, animation="slide", x=0.5, y=0.25))
    doc = ass.document(p, "#FFD60A")
    (event,) = [l for l in doc.splitlines() if l.startswith("Dialogue:")]
    assert ",Hook," in event
    assert "\\move(540,640,540,480,0,250)\\fad(200,0)" in event
    assert "\\fnNoto Sans\\b1\\i0" in event
    assert "\\bord8" in event and event.endswith("}Big hook")


def test_fisheye_text_is_left_to_the_image_renderer():
    p = Project()
    p.texts.append(Text(text="Bend", style="fisheye"))
    assert "Dialogue:" not in ass.document(p, "#FFD60A")


def test_wrap_breaks_long_lines():
    font = fonts.load("Noto Sans", True, False, 96)
    lines = fonts.wrap("word " * 30, font, 1015)
    assert len(lines) > 1
    assert all(fonts.text_width(font, l) <= 1015 for l in lines)
```

- [ ] **Step 2: Run them to verify they fail**

Run: `uv run pytest tests/test_ass.py -v`
Expected: FAIL with `ImportError`

- [ ] **Step 3: Write `util.py`**

`reelcut/core/render/util.py`:
```python
"""Number formatting shared by the filter graph and the subtitle file."""

import math


def num(value: float, decimals: int = 3) -> str:
    text = f"{value:.{decimals}f}"
    if "." in text:
        text = text.rstrip("0").rstrip(".")
    return "0" if text in ("-0", "") else text


def qround(x: float) -> int:
    """Round half away from zero, as Qt's qRound does (Python's round() rounds half to even)."""
    return math.floor(x + 0.5) if x >= 0 else -math.floor(-x + 0.5)


def even(value: float) -> int:
    rounded = math.ceil(value)
    return rounded + (rounded % 2)
```

- [ ] **Step 4: Write `fonts.py`**

`reelcut/core/render/fonts.py`:
```python
"""Finding fonts with fontconfig, measuring and wrapping text the way the preview does."""

from __future__ import annotations

import functools
import subprocess

from PIL import ImageFont


@functools.lru_cache(maxsize=64)
def font_file(family: str, bold: bool = False, italic: bool = False) -> str:
    pattern = family + (":weight=bold" if bold else "") + (":slant=italic" if italic else "")
    out = subprocess.run(["fc-match", "-f", "%{file}", pattern], capture_output=True, text=True, timeout=10)
    if out.returncode != 0 or not out.stdout:
        raise RuntimeError(f"fontconfig can't find a font for {pattern!r}")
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
```

- [ ] **Step 5: Write `ass.py`**

`reelcut/core/render/ass.py`:
```python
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
```

- [ ] **Step 6: Run the tests to verify they pass**

Run: `uv run pytest tests/test_ass.py -v`
Expected: 7 passed. If `test_plain_text_tags` fails on `\bord8`: the default plain outline is 8 px, so `outlined` is true and the tag is `\bord8` (num(8 + 0, 2) = "8").

- [ ] **Step 7: Commit**

```bash
git add -A
git commit -m "Port caption and text rendering to an ASS document generator

Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```

---

### Task 10: Fisheye text image

**Files:**
- Create: `reelcut/core/render/fisheye.py`
- Test: `tests/test_fisheye.py`

**Interfaces:**
- Consumes: `model.Text`, `fonts.load`, `fonts.wrap`, `fonts.text_width`, `util.qround`, `constants`.
- Produces: `render(text: Text) -> PIL.Image.Image` (RGBA, 1080×1920, transparent except the bent text, its box and its shadow).

- [ ] **Step 1: Write the failing tests**

`tests/test_fisheye.py`:
```python
import numpy as np

from reelcut.core.model import Text
from reelcut.core.render import fisheye


def alpha(img):
    return np.asarray(img)[..., 3]


def test_renders_a_full_frame_with_text_around_its_center():
    img = fisheye.render(Text(text="BIG BEND", style="fisheye", x=0.5, y=0.3))
    assert img.size == (1080, 1920) and img.mode == "RGBA"
    a = alpha(img)
    assert a[0, 0] == 0 and a[-1, -1] == 0
    ys, xs = np.nonzero(a > 128)
    assert abs(xs.mean() - 540) < 60
    assert abs(ys.mean() - 576) < 60


def test_bulge_changes_the_picture_and_empty_text_is_blank():
    flat = alpha(fisheye.render(Text(text="BEND", style="fisheye", bulge=0.0)))
    bent = alpha(fisheye.render(Text(text="BEND", style="fisheye", bulge=1.0)))
    assert (flat != bent).any()
    assert alpha(fisheye.render(Text(text="  ", style="fisheye"))).max() == 0


def test_box_is_drawn_behind_the_text():
    img = fisheye.render(Text(text="BOX", style="fisheye", box="#FF0000FF", y=0.5, bulge=0.0))
    px = np.asarray(img)
    ys, xs = np.nonzero(px[..., 3] > 250)
    red = px[ys, xs]
    assert ((red[:, 0] > 200) & (red[:, 1] < 60)).sum() > 1000
```

- [ ] **Step 2: Run them to verify they fail**

Run: `uv run pytest tests/test_fisheye.py -v`
Expected: FAIL with `ImportError`

- [ ] **Step 3: Write the module**

`reelcut/core/render/fisheye.py`:
```python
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
```

- [ ] **Step 4: Run the tests to verify they pass**

Run: `uv run pytest tests/test_fisheye.py -v`
Expected: 3 passed

- [ ] **Step 5: Commit**

```bash
git add -A
git commit -m "Port fisheye text rendering to Pillow and numpy

Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```

---

### Task 11: Clip chains, framing and joining

**Files:**
- Create: `reelcut/core/render/clips.py`
- Test: `tests/test_render_clips.py`

**Interfaces:**
- Consumes: `model`, `timeline`, `constants`, `util` (`num`, `qround`, `even`).
- Produces:
  - `AUDIO_FORMAT: str`
  - `framing_filter(clip) -> str`; `motion_filter(clip, fps) -> str`; `atempo_chain(speed) -> str`
  - `clip_video_chain(clip, input_label: str, fps: int) -> str`; `still_input_args(clip, fps) -> list[str]`; `input_args(clip, fps) -> list[str]`
  - `clip_chains(project, with_video, with_audio, audio_format, masks: dict[int, int] | None = None, grades: dict[int, str] | None = None, body=None) -> list[str]` (masks: clip index → ffmpeg input number; grades: clip index → cube file; `body` is `fx.body_statements`, passed in to avoid an import cycle)
  - `join_clips(project, with_video, with_audio) -> list[str]` (produces `[vcat]` and/or `[acat]`)

- [ ] **Step 1: Write the failing tests**

`tests/test_render_clips.py`:
```python
from reelcut.core.model import Clip, Project
from reelcut.core.render import clips


def test_framing_covers_then_zooms_and_pans():
    c = Clip("/a.mp4", out=1.0, width=2160, height=3840)
    assert clips.framing_filter(c) == "scale=1080:1920:flags=lanczos,crop=1080:1920:0:0"
    c.zoom, c.pan_x = 2.0, 1.0
    assert clips.framing_filter(c) == "scale=2160:3840:flags=lanczos,crop=1080:1920:1080:960"


def test_atempo_splits_slow_speeds():
    assert clips.atempo_chain(0.25) == "atempo=0.5,atempo=0.5"
    assert clips.atempo_chain(2.0) == "atempo=2"
    assert clips.atempo_chain(0.75) == "atempo=0.75"


def test_photo_motion_and_inputs():
    photo = Clip("/p.png", out=2.5, still=True, audio=False, motion="zoom-in", source_duration=30, width=2160, height=3840)
    assert "zoompan=z='1+0.12*on/75'" in clips.motion_filter(photo, 30)
    assert clips.still_input_args(photo, 30) == ["-loop", "1", "-framerate", "30", "-t", "2.6"]
    assert clips.input_args(photo, 30)[-2:] == ["-i", "/p.png"]
    chain = clips.clip_video_chain(photo, "[0:v]", 30)
    assert chain.startswith("[0:v]trim=duration=2.5,setpts=PTS-STARTPTS,scale=1080:1920")
    assert chain.endswith(",setsar=1,fps=30,format=yuv420p")


def test_video_chain_trims_and_speeds():
    c = Clip("/a.mp4", in_=1.0, out=3.0, speed=2.0, width=1080, height=1920)
    assert clips.clip_video_chain(c, "[1:v]", 60) == (
        "[1:v]trim=start=1:end=3,setpts=(PTS-STARTPTS)/2,scale=1080:1920:flags=lanczos,"
        "crop=1080:1920:0:0,setsar=1,fps=60,format=yuv420p")


def two_clip_project(transition=None):
    p = Project()
    p.clips.append(Clip("/a.mp4", out=2.0, source_duration=5.0, transition=transition))
    p.clips.append(Clip("/b.mp4", out=2.0, source_duration=5.0, audio=False))
    return p


def test_join_without_transitions_is_one_concat():
    assert clips.join_clips(two_clip_project(), True, True) == ["[v0][a0][v1][a1]concat=n=2:v=1:a=1[vcat][acat]"]


def test_join_with_a_transition_uses_xfade_at_the_next_start():
    out = clips.join_clips(two_clip_project("dip-black"), True, True)
    assert out == ["[v0][v1]xfade=transition=fadeblack:duration=0.5:offset=1.5[vcat]",
                   "[a0][a1]acrossfade=d=0.5:c1=tri:c2=tri[acat]"]


def test_silent_clip_gets_generated_silence():
    chains = clips.clip_chains(two_clip_project(), True, True, clips.AUDIO_FORMAT)
    assert chains[1] == f"[0:a]atrim=start=0:end=2,asetpts=PTS-STARTPTS,{clips.AUDIO_FORMAT}[a0]"
    assert chains[3] == f"anullsrc=r=48000:cl=stereo,atrim=duration=2,{clips.AUDIO_FORMAT}[a1]"
```

- [ ] **Step 2: Run them to verify they fail**

Run: `uv run pytest tests/test_render_clips.py -v`
Expected: FAIL with `ImportError`

- [ ] **Step 3: Write the module**

`reelcut/core/render/clips.py`:
```python
"""Per-clip filter chains and joining the main track. A port of the clip parts of src/exportgraph.cpp."""

from __future__ import annotations

import os

from .. import constants as C
from .. import timeline
from ..model import Clip, Project
from .util import even, num, qround

W, H = C.WIDTH, C.HEIGHT
AUDIO_FORMAT = "aformat=sample_fmts=fltp:sample_rates=48000:channel_layouts=stereo"
IMAGE_EXTS = {".jpg", ".jpeg", ".png", ".webp", ".bmp", ".tif", ".tiff", ".heic", ".heif", ".avif"}


def framing_filter(clip: Clip) -> str:
    w = clip.width if clip.width > 0 else W
    h = clip.height if clip.height > 0 else H
    scale = max(W / w, H / h) * min(max(clip.zoom, 1.0), 3.0)
    sw, sh = max(W, even(w * scale)), max(H, even(h * scale))
    x = qround((sw - W) * (min(max(clip.pan_x, -1.0), 1.0) + 1.0) / 2.0)
    y = qround((sh - H) * (min(max(clip.pan_y, -1.0), 1.0) + 1.0) / 2.0)
    return f"scale={sw}:{sh}:flags=lanczos,crop={W}:{H}:{x}:{y}"


def motion_filter(clip: Clip, fps: int) -> str:
    if not clip.still or clip.motion == "none":
        return ""
    n = str(max(1, qround(clip.duration * fps)))
    y = "ih/2-ih/zoom/2"
    if clip.motion == "zoom-in":
        z, x = f"1+0.12*on/{n}", "iw/2-iw/zoom/2"
    elif clip.motion == "zoom-out":
        z, x = f"1.12-0.12*on/{n}", "iw/2-iw/zoom/2"
    elif clip.motion == "pan-left":
        z, x = "1.12", f"(iw-iw/zoom)*(1-on/{n})"
    else:
        z, x = "1.12", f"(iw-iw/zoom)*on/{n}"
    return f"scale={W * 2}:{H * 2}:flags=bicubic,zoompan=z='{z}':x='{x}':y='{y}':d=1:s={W}x{H}:fps={fps}"


def atempo_chain(speed: float) -> str:
    stages = []
    rest = min(max(speed, 0.25), 4.0)
    while rest < 0.5:
        stages.append("atempo=0.5")
        rest /= 0.5
    stages.append(f"atempo={num(rest, 4)}")
    return ",".join(stages)


def clip_video_chain(clip: Clip, input_label: str, fps: int) -> str:
    if clip.still:
        motion = motion_filter(clip, fps)
        return (f"{input_label}trim=duration={num(clip.duration)},setpts=PTS-STARTPTS,{framing_filter(clip)}"
                f"{',' + motion if motion else ''},setsar=1,fps={fps},format=yuv420p")
    return (f"{input_label}trim=start={num(clip.in_)}:end={num(clip.out)},setpts=(PTS-STARTPTS)/{num(clip.speed, 4)},"
            f"{framing_filter(clip)},setsar=1,fps={fps},format=yuv420p")


def still_input_args(clip: Clip, fps: int) -> list[str]:
    if not clip.still:
        return []
    ext = os.path.splitext(clip.path)[1].lower()
    # Only the image demuxers take -loop/-framerate; a one-frame video or a GIF loops as a stream.
    args = ["-loop", "1", "-framerate", str(fps)] if ext in IMAGE_EXTS else ["-stream_loop", "-1"]
    return args + ["-t", num(clip.duration + 0.1)]


def input_args(clip: Clip, fps: int) -> list[str]:
    return still_input_args(clip, fps) + ["-i", clip.path]


def clip_chains(project: Project, with_video: bool, with_audio: bool, audio_format: str,
                masks: dict[int, int] | None = None, grades: dict[int, str] | None = None, body=None) -> list[str]:
    masks, grades = masks or {}, grades or {}
    chains: list[str] = []
    for i, c in enumerate(project.clips):
        if with_video:
            picture = clip_video_chain(c, f"[{i}:v]", project.fps)
            if grades.get(i):
                picture += f",lut3d=file={grades[i]}:interp=tetrahedral,format=yuv420p"
            if i in masks and c.body and body is not None:
                chains.append(picture + f"[vb{i}]")
                chains.extend(body(c, f"[vb{i}]", f"[{masks[i]}:v]", f"[v{i}]", i, project.fps))
            else:
                chains.append(picture + f"[v{i}]")
        if not with_audio:
            continue
        if c.audio and not c.still:
            chain = f"[{i}:a]atrim=start={num(c.in_)}:end={num(c.out)},asetpts=PTS-STARTPTS"
            if c.speed != 1.0:
                chain += "," + atempo_chain(c.speed)
            chains.append(f"{chain},{audio_format}[a{i}]")
        else:
            # A clip without sound still needs its length of silence, or later sound slides out of sync.
            chains.append(f"anullsrc=r=48000:cl=stereo,atrim=duration={num(c.duration)},{audio_format}[a{i}]")
    return chains


def join_clips(project: Project, with_video: bool, with_audio: bool) -> list[str]:
    clips = project.clips
    n = len(clips)
    any_overlap = any(timeline.overlap(clips, i) > 0 for i in range(n - 1))
    if not any_overlap or n < 2:
        inputs = "".join((f"[v{i}]" if with_video else "") + (f"[a{i}]" if with_audio else "") for i in range(n))
        return [f"{inputs}concat=n={n}:v={int(with_video)}:a={int(with_audio)}"
                + ("[vcat]" if with_video else "") + ("[acat]" if with_audio else "")]
    starts = timeline.clip_starts(clips)
    out: list[str] = []
    video, audio = "[v0]", "[a0]"
    for i in range(1, n):
        ov = timeline.overlap(clips, i - 1)
        last = i == n - 1
        next_video = "[vcat]" if last else f"[vj{i}]"
        next_audio = "[acat]" if last else f"[aj{i}]"
        if ov > 0:
            xfade = C.TRANSITIONS[clips[i - 1].transition][1]
            if with_video:
                out.append(f"{video}[v{i}]xfade=transition={xfade}:duration={num(ov)}:offset={num(starts[i])}{next_video}")
            if with_audio:
                out.append(f"{audio}[a{i}]acrossfade=d={num(ov)}:c1=tri:c2=tri{next_audio}")
        else:
            # concat hands back a 1/1000000 clock; a later xfade insists on 1/fps.
            if with_video:
                out.append(f"{video}[v{i}]concat=n=2:v=1:a=0,settb=1/{project.fps}{next_video}")
            if with_audio:
                out.append(f"{audio}[a{i}]concat=n=2:v=0:a=1{next_audio}")
        video, audio = next_video, next_audio
    return out
```

- [ ] **Step 4: Run the tests to verify they pass**

Run: `uv run pytest tests/test_render_clips.py -v`
Expected: 8 passed

- [ ] **Step 5: Commit**

```bash
git add -A
git commit -m "Port clip framing, motion and joining to the render graph

Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```

---

### Task 12: Effects, body effects and the full graph

**Files:**
- Create: `reelcut/core/render/fx.py`, `reelcut/core/render/graph.py`
- Test: `tests/test_render_graph.py`

**Interfaces:**
- Consumes: `clips.*`, `timeline`, `model`, `util`, `constants`.
- Produces:
  - `fx.effect_chain(effect, in_label, out_label, serial, fps) -> list[str]`; `fx.body_statements(clip, in_label, mask_label, out_label, serial, fps) -> list[str]`
  - `graph.Assets` dataclass: `output=""`, `encoder="h264_nvenc"`, `ass_file=""`, `lut_file=""`, `filter_file=""`, `grade_file=""`, `clip_grades: dict[str, str]` (clip id → cube file), `text_images: dict[str, str]` (text id → absolute PNG path), `masks: dict[str, str]` (clip id → absolute mask video)
  - `graph.export_args(project, assets) -> list[str]` (ffmpeg arguments without the leading `ffmpeg`, with `-progress pipe:1`)
  - `graph.frame_args(project, assets, time, png, width) -> list[str]`
  - The work-file names in `Assets` are plain names relative to ffmpeg's working directory (the work dir), because filter syntax would need other paths escaped twice.

- [ ] **Step 1: Write the failing tests**

`tests/test_render_graph.py`:
```python
from reelcut.core.model import Clip, Effect, Placement, Project, Text, Track
from reelcut.core.render import fx, graph


def project():
    p = Project()
    p.clips.append(Clip("/a.mp4", out=2.0, source_duration=5.0, width=1080, height=1920, id="clip_a"))
    p.clips.append(Clip("/b.mp4", out=2.0, source_duration=5.0, width=1080, height=1920, id="clip_b"))
    return p


def fc(args):
    return args[args.index("-filter_complex") + 1]


def test_vignette_effect_chain():
    e = Effect("vignette", start=1.0, end=2.5, intensity=0.6)
    assert fx.effect_chain(e, "[vcat]", "[vfx]", 0, 30) == [
        "[vcat]split[fxb0][fxw0]", "[fxw0]vignette=angle=0.58[fxd0]",
        "[fxb0][fxd0]overlay=enable='between(t,1,2.5)'[vfx]"]


def test_every_effect_kind_builds():
    for kind in ("shake", "zoom-pulse", "strobe", "vhs", "rgb-split", "glitch", "vignette", "blur", "grain",
                 "mono-flicker", "invert", "mirror", "light-trails"):
        out = fx.effect_chain(Effect(kind), "[in]", "[out]", 3, 30)
        assert out[-1].endswith("[out]")


def test_body_backdrop_statements():
    c = Clip("/a.mp4", out=2.0, body="backdrop", body_amount=0.5)
    s = fx.body_statements(c, "[vb0]", "[5:v]", "[v0]", 0, 30)
    assert s[0] == "[5:v]setpts=PTS-STARTPTS,fps=30,settb=1/30,scale=1080:1920:flags=bicubic,format=gbrp[bmask0]"
    assert s[-1] == "[bbg0][bpic0][bmask0]maskedmerge,format=yuv420p,fps=30,settb=1/30[v0]"


def test_export_args_basic_shape():
    p = project()
    args = graph.export_args(p, graph.Assets(output="/out.mp4"))
    assert args[:6] == ["-hide_banner", "-nostdin", "-y", "-progress", "pipe:1", "-nostats"]
    g = fc(args)
    assert g.endswith("loudnorm=I=-14:TP=-1.5:LRA=11,aresample=48000[aout]")
    assert "[vcat]null[vout]" in g
    assert args[args.index("-c:v") + 1] == "h264_nvenc"
    assert args[args.index("-r") + 1] == "30" and args[args.index("-g") + 1] == "60"
    assert args[-3:] == ["-t", "4", "/out.mp4"]


def test_libx264_fallback_args():
    args = graph.export_args(project(), graph.Assets(output="/o.mp4", encoder="libx264"))
    assert args[args.index("-c:v") + 1] == "libx264" and args[args.index("-crf") + 1] == "17"


def test_music_ducks_under_the_clips():
    p = project()
    p.music.path = "/song.m4a"
    g = fc(graph.export_args(p, graph.Assets(output="/o.mp4")))
    assert "[2:a]atrim=start=0:duration=4,asetpts=PTS-STARTPTS,volume=0.35," in g
    assert "[mus][key]sidechaincompress=threshold=0.03:ratio=8:attack=20:release=400[ducked]" in g


def test_look_text_and_luts_in_order():
    p = project()
    p.look.exposure = 0.4
    p.look.temperature = 0.2
    assets = graph.Assets(output="/o.mp4", ass_file="captions.ass", filter_file="filter.cube",
                          grade_file="grade.cube", lut_file="look.cube")
    g = fc(graph.export_args(p, assets))
    assert ("[vcat]eq=brightness=0.1:contrast=1:saturation=1,colortemperature=temperature=6000,"
            "lut3d=file=grade.cube:interp=tetrahedral,lut3d=file=filter.cube:interp=tetrahedral,"
            "lut3d=file=look.cube,format=yuv444p,ass=filename=captions.ass,"
            "scale=flags=lanczos+accurate_rnd+full_chroma_int,format=yuv420p[vout]") in g


def test_overlay_clip_is_placed_and_timed():
    p = project()
    t = Track(kind="overlay")
    t.items.append(Clip("/c.mp4", out=1.0, source_duration=5.0, width=1080, height=1920,
                        place=Placement(start=1.0, scale=0.5, x=0.25, y=0.25)))
    p.tracks.append(t)
    args = graph.export_args(p, graph.Assets(output="/o.mp4"))
    g = fc(args)
    assert ",scale=540:960:flags=lanczos,setpts=PTS+1/TB[ly0]" in g
    assert "[vcat][ly0]overlay=x=0:y=0:eof_action=pass:enable='between(t,1,2)'[vlay]" in g
    assert "amix=inputs=2:duration=first:normalize=0[alay]" in g
    assert args.count("-i") == 3


def test_fisheye_image_is_an_input_with_alpha_fades():
    p = project()
    p.texts.append(Text(text="Bend", style="fisheye", start=0.5, end=2.0, animation="fade", id="txt_f"))
    assets = graph.Assets(output="/o.mp4", text_images={"txt_f": "/work/text0.png"})
    args = graph.export_args(p, assets)
    i = args.index("/work/text0.png")
    assert args[i - 7:i + 1] == ["-loop", "1", "-framerate", "30", "-t", "2.1", "-i", "/work/text0.png"]
    g = fc(args)
    assert "[2:v]format=rgba,fade=t=in:st=0.5:d=0.25:alpha=1,fade=t=out:st=1.85:d=0.15:alpha=1[ft0]" in g


def test_frame_args_seek_the_output():
    args = graph.frame_args(project(), graph.Assets(), 1.0, "frame.png", 540)
    assert args[-5:] == ["-ss", "1", "-frames:v", "1", "frame.png"]
    assert ",scale=540:-2[vout]" in fc(args)
```

- [ ] **Step 2: Run them to verify they fail**

Run: `uv run pytest tests/test_render_graph.py -v`
Expected: FAIL with `ImportError`

- [ ] **Step 3: Write `fx.py`**

`reelcut/core/render/fx.py`:
```python
"""Video effects and body effects as filter chains. Ports of src/effects.cpp and src/bodyeffects.cpp."""

from __future__ import annotations

from .. import constants as C
from ..model import Clip, Effect
from .util import num, qround

W, H = C.WIDTH, C.HEIGHT


def effect_chain(e: Effect, in_label: str, out_label: str, serial: int, fps: int) -> list[str]:
    i = min(max(e.intensity, 0.0), 1.0)
    s = min(max(e.speed, 0.0), 1.0)
    T = f"(t-{num(e.start)})"
    base, work, done = f"[fxb{serial}]", f"[fxw{serial}]", f"[fxd{serial}]"
    enable = f"between(t,{num(e.start)},{num(e.end)})"
    k = e.kind
    if k == "shake":
        amp, freq = 10 + 40 * i, 12 + 40 * s
        chain = (f"scale={qround(W * 1.1) // 2 * 2}:{qround(H * 1.1) // 2 * 2},crop={W}:{H}:"
                 f"x='(iw-ow)/2+{num(amp)}*sin({T}*{num(freq)})':y='(ih-oh)/2+{num(amp)}*cos({T}*{num(freq)}*1.37)'")
    elif k == "zoom-pulse":
        depth, rate = 0.05 + 0.25 * i, 0.5 + 3.5 * s
        chain = (f"zoompan=z='1+{num(depth)}*abs(sin(PI*{num(rate)}*(in_time-{num(e.start)})))':"
                 f"x='iw/2-iw/zoom/2':y='ih/2-ih/zoom/2':d=1:s={W}x{H}:fps={fps}")
    elif k == "strobe":
        rate = 1 + 7 * s
        chain = f"eq=brightness='{num(0.2 + 0.6 * i)}*exp(-pow(mod({T}*{num(rate)},1)*6,2))':eval=frame"
    elif k == "vhs":
        shift = max(1, qround(3 + 9 * i))
        chain = (f"rgbashift=rh={shift}:bh=-{shift},eq=saturation=1.25,noise=alls={qround(8 + 22 * i)}:allf=t,"
                 f"drawgrid=w=iw:h=4:t=1:color=black@{num(0.15 + 0.35 * i, 2)}")
    elif k == "rgb-split":
        shift = max(1, qround(6 + 30 * i))
        chain = f"rgbashift=rh=-{shift}:bh={shift}:gv={shift // 3}"
    elif k == "glitch":
        amp, rate = 30 + 120 * i, 4 + 20 * s
        chain = (f"scale={qround(W * 1.2) // 2 * 2}:{qround(H * 1.1) // 2 * 2},crop={W}:{H}:"
                 f"x='(iw-ow)/2+{num(amp)}*(random(1)-0.5)*gt(random(2),0.6)':"
                 f"y='(ih-oh)/2+{num(amp / 3)}*gt(mod({T}*{num(rate)},1),0.85)',"
                 f"rgbashift=rh={qround(4 + 12 * i)}:bh=-{qround(4 + 12 * i)}")
    elif k == "vignette":
        chain = f"vignette=angle={num(0.25 + 0.55 * i, 3)}"
    elif k == "blur":
        chain = f"gblur=sigma={num(2 + 28 * i, 1)}"
    elif k == "grain":
        chain = f"noise=alls={qround(6 + 34 * i)}:allf=t+u"
    elif k == "mono-flicker":
        rate = 1 + 9 * s
        chain = f"hue=s=0,eq=contrast={num(1.0 + 0.4 * i)}"
        enable += f"*lt(mod({T}*{num(rate)},1),0.5)"
    elif k == "invert":
        mix = f"'val+{num(i, 3)}*(maxval-2*val)'"
        chain = f"lutrgb=r={mix}:g={mix}:b={mix},format=yuv420p"
    elif k == "mirror":
        n = serial
        return [f"{in_label}split[fxm{n}][fxs{n}]", f"[fxs{n}]crop=iw/2:ih:0:0,split[fxl{n}][fxr{n}]",
                f"[fxr{n}]hflip[fxf{n}]", f"[fxl{n}][fxf{n}]hstack{done}",
                f"[fxm{n}]{done}overlay=enable='{enable}'{out_label}"]
    elif k == "light-trails":
        chain = f"lagfun=decay={num(0.9 + 0.08 * i, 3)}"
    else:
        return [f"{in_label}null{out_label}"]
    return [f"{in_label}split{base}{work}", f"{work}{chain}{done}", f"{base}{done}overlay=enable='{enable}'{out_label}"]


def body_statements(clip: Clip, in_label: str, mask_label: str, out_label: str, serial: int, fps: int) -> list[str]:
    a = min(max(clip.body_amount, 0.0), 1.0)
    n = str(serial)
    # maskedmerge weights each plane by the mask's same plane, so everything meets in planar RGB.
    clock = f"fps={fps},settb=1/{fps}"
    s = [f"{mask_label}setpts=PTS-STARTPTS,{clock},scale={W}:{H}:flags=bicubic,format=gbrp[bmask{n}]"]
    if clip.body == "neon-outline":
        gain = num(2.0 + 6.0 * a, 2)
        s.append(f"{in_label}settb=1/{fps},format=gbrp,split[bpic{n}][bcol{n}]")
        s.append(f"[bcol{n}]lutrgb=r=0:g=235:b=255,format=gbrp[bneon{n}]")
        s.append(f"[bmask{n}]edgedetect=low=0.05:high=0.2,gblur=sigma={num(3 + 6 * a, 1)},"
                 f"lutrgb=r='min(val*{gain},255)':g='min(val*{gain},255)':b='min(val*{gain},255)',format=gbrp[bglow{n}]")
        s.append(f"[bpic{n}][bneon{n}][bglow{n}]maskedmerge,format=yuv420p,{clock}{out_label}")
        return s
    if clip.body == "background-blur":
        background = f"gblur=sigma={num(4 + 36 * a, 1)}"
    elif clip.body == "color-pop":
        background = f"hue=s={num(1.0 - a, 3)}"
    elif clip.body == "spotlight":
        background = f"eq=brightness={num(-0.35 * a, 3)}:saturation={num(1.0 - 0.5 * a, 3)}"
    else:  # backdrop: the background fades to a deep blue-grey
        background = (f"lutrgb=r='val*{num(1.0 - a, 3)}+{num(24 * a, 1)}':g='val*{num(1.0 - a, 3)}+{num(26 * a, 1)}':"
                      f"b='val*{num(1.0 - a, 3)}+{num(40 * a, 1)}'")
    s.append(f"{in_label}settb=1/{fps},format=gbrp,split[bpic{n}][bback{n}]")
    s.append(f"[bback{n}]{background},format=gbrp[bbg{n}]")
    s.append(f"[bbg{n}][bpic{n}][bmask{n}]maskedmerge,format=yuv420p,{clock}{out_label}")
    return s
```

- [ ] **Step 4: Write `graph.py`**

`reelcut/core/render/graph.py`:
```python
"""The whole ffmpeg invocation for a project. A port of exportArgs/frameArgs in src/exportgraph.cpp."""

from __future__ import annotations

from dataclasses import dataclass, field

from .. import constants as C
from .. import timeline
from ..model import Project
from . import clips as clipgraph
from .fx import body_statements, effect_chain
from .util import even, num, qround

W, H = C.WIDTH, C.HEIGHT
TO_420 = "scale=flags=lanczos+accurate_rnd+full_chroma_int,format=yuv420p"


@dataclass
class Assets:
    output: str = ""
    encoder: str = "h264_nvenc"
    ass_file: str = ""
    lut_file: str = ""
    filter_file: str = ""
    grade_file: str = ""
    clip_grades: dict[str, str] = field(default_factory=dict)
    text_images: dict[str, str] = field(default_factory=dict)
    masks: dict[str, str] = field(default_factory=dict)


class _Inputs:
    """Numbers ffmpeg inputs in the order they are added."""

    def __init__(self):
        self.args: list[str] = []
        self.count = 0

    def add(self, args: list[str]) -> int:
        self.args += args
        self.count += 1
        return self.count - 1


def _base(project: Project) -> str:
    return "[vlay]" if project.overlay_clips() else "[vcat]"


def _layer_chains(project: Project, inputs: list[int]) -> list[str]:
    out: list[str] = []
    below = "[vcat]"
    layers = project.overlay_clips()
    for k, clip in enumerate(layers):
        place = clip.place
        w, h = max(2, even(W * place.scale)), max(2, even(H * place.scale))
        x, y = qround(place.x * W - w / 2), qround(place.y * H - h / 2)
        pad = f"[ly{k}]"
        nxt = "[vlay]" if k == len(layers) - 1 else f"[vl{k}]"
        picture = clipgraph.clip_video_chain(clip, f"[{inputs[k]}:v]", project.fps)
        if w != W or h != H:
            picture += f",scale={w}:{h}:flags=lanczos"
        out.append(f"{picture},setpts=PTS+{num(place.start)}/TB{pad}")
        out.append(f"{below}{pad}overlay=x={x}:y={y}:eof_action=pass:"
                   f"enable='between(t,{num(place.start)},{num(timeline.overlay_end(clip))})'{nxt}")
        below = nxt
    return out


def _layer_audio(project: Project, inputs: list[int], graph: list[str]) -> list[str]:
    labels = []
    for k, clip in enumerate(project.overlay_clips()):
        if not clip.audio or clip.still:
            continue
        chain = f"[{inputs[k]}:a]atrim=start={num(clip.in_)}:end={num(clip.out)},asetpts=PTS-STARTPTS"
        if clip.speed != 1.0:
            chain += "," + clipgraph.atempo_chain(clip.speed)
        label = f"[la{k}]"
        graph.append(f"{chain},{clipgraph.AUDIO_FORMAT},adelay={qround(clip.place.start * 1000)}:all=1{label}")
        labels.append(label)
    return labels


def _effect_chains(project: Project) -> list[str]:
    out: list[str] = []
    label = _base(project)
    for i, e in enumerate(project.effects):
        nxt = "[vfx]" if i == len(project.effects) - 1 else f"[vfx{i}]"
        out += effect_chain(e, label, nxt, i, project.fps)
        label = nxt
    return out


def _video_finish(project: Project, assets: Assets, text_inputs: dict[int, int]) -> str:
    video: list[str] = []
    look = project.look
    if not look.is_neutral():
        video.append(f"eq=brightness={num(look.exposure * 0.25)}:contrast={num(1.0 + look.contrast * 0.5)}:"
                     f"saturation={num(1.0 + look.saturation)}")
        if look.temperature != 0.0:
            video.append(f"colortemperature=temperature={qround(6500 - look.temperature * 2500)}")
    if assets.grade_file:
        video.append(f"lut3d=file={assets.grade_file}:interp=tetrahedral")
    if assets.filter_file:
        video.append(f"lut3d=file={assets.filter_file}:interp=tetrahedral")
    if assets.lut_file:
        video.append(f"lut3d=file={assets.lut_file}")
    has_text = bool(assets.ass_file) or bool(text_inputs)
    if has_text:
        video.append("format=yuv444p")  # draw text at full color resolution, then down to 4:2:0
    if assets.ass_file:
        video.append(f"ass=filename={assets.ass_file}")
    finish = "," + TO_420 if has_text else ""
    label = "[vfx]" if project.effects else _base(project)
    body = ",".join(video) if video else "null"
    if not text_inputs:
        return f"{label}{body}{finish}[vout]"
    out = [f"{label}{body}[vlook]"]
    below = "[vlook]"
    order = sorted(text_inputs)
    for k, ti in enumerate(order):
        t = project.texts[ti]
        s, e = num(t.start), num(t.end)
        fades = []
        if t.animation in ("fade", "pop"):
            fades.append(f"fade=t=in:st={s}:d=0.25:alpha=1")
        if t.animation == "slide":
            fades.append(f"fade=t=in:st={s}:d=0.2:alpha=1")
        if t.animation == "fade":
            fades.append(f"fade=t=out:st={num(max(t.start, t.end - 0.15))}:d=0.15:alpha=1")
        y = f"'160*max(0,1-(t-{s})/0.25)'" if t.animation == "slide" else "0"
        pad = f"[ft{k}]"
        last = k == len(order) - 1
        nxt = "[vout]" if last else f"[vt{k}]"
        out.append(f"[{text_inputs[ti]}:v]format=rgba{',' + ','.join(fades) if fades else ''}{pad}")
        out.append(f"{below}{pad}overlay=x=0:y={y}:enable='between(t,{s},{e})':format=yuv444"
                   f"{finish if last else ''}{nxt}")
        below = nxt
    return ";".join(out)


def _inputs(project: Project, assets: Assets, with_music: bool):
    inputs = _Inputs()
    for clip in project.clips:
        inputs.add(clipgraph.input_args(clip, project.fps))
    music = inputs.add(["-i", project.music.path]) if with_music and project.music.path else None
    masks = {}
    for i, clip in enumerate(project.clips):
        if clip.body and clip.id in assets.masks:
            masks[i] = inputs.add(["-i", assets.masks[clip.id]])
    texts = {}
    for i, t in enumerate(project.texts):
        if t.id in assets.text_images:
            texts[i] = inputs.add(["-loop", "1", "-framerate", str(project.fps), "-t", num(t.end + 0.1),
                                   "-i", assets.text_images[t.id]])
    layers = [inputs.add(clipgraph.input_args(c, project.fps)) for c in project.overlay_clips()]
    return inputs, music, masks, texts, layers


def _grades(project: Project, assets: Assets) -> dict[int, str]:
    return {i: assets.clip_grades[c.id] for i, c in enumerate(project.clips) if c.id in assets.clip_grades}


def export_args(project: Project, assets: Assets) -> list[str]:
    total = timeline.duration(project)
    inputs, music, masks, texts, layers = _inputs(project, assets, with_music=True)
    args = ["-hide_banner", "-nostdin", "-y", "-progress", "pipe:1", "-nostats"] + inputs.args
    graph = clipgraph.clip_chains(project, True, True, clipgraph.AUDIO_FORMAT, masks, _grades(project, assets),
                                  body_statements)
    graph += clipgraph.join_clips(project, True, True)
    graph += _layer_chains(project, layers)
    graph += _effect_chains(project)
    graph.append(_video_finish(project, assets, texts))

    voice = "[acat]"
    layer_sound = _layer_audio(project, layers, graph)
    if layer_sound:
        graph.append(f"{voice}{''.join(layer_sound)}amix=inputs={len(layer_sound) + 1}:duration=first:normalize=0[alay]")
        voice = "[alay]"
    if music is not None:
        graph.append(f"[{music}:a]atrim=start={num(project.music.offset)}:duration={num(total)},asetpts=PTS-STARTPTS,"
                     f"volume={num(project.music.volume)},{clipgraph.AUDIO_FORMAT}[mus]")
        track = "[mus]"
        if project.music.duck:
            graph.append(f"{voice}asplit=2[voice][key]")
            graph.append("[mus][key]sidechaincompress=threshold=0.03:ratio=8:attack=20:release=400[ducked]")
            voice, track = "[voice]", "[ducked]"
        graph.append(f"{voice}{track}amix=inputs=2:duration=first:normalize=0[mix]")
        voice = "[mix]"
    # A reel with no sound is left alone: loudnorm turns crossfaded digital silence into NaN samples AAC rejects.
    has_sound = bool(project.music.path) or any(c.audio and not c.still for c in project.clips + project.overlay_clips())
    graph.append(f"{voice}{'loudnorm=I=-14:TP=-1.5:LRA=11,' if has_sound else ''}aresample=48000[aout]")

    args += ["-filter_complex", ";".join(graph), "-map", "[vout]", "-map", "[aout]"]
    if assets.encoder == "h264_nvenc":
        args += ["-c:v", "h264_nvenc", "-preset", "p5", "-rc", "vbr", "-cq", "18", "-b:v", "0",
                 "-maxrate", "20M", "-bufsize", "40M"]
    else:
        args += ["-c:v", assets.encoder, "-preset", "medium", "-crf", "17"]
    args += ["-profile:v", "high", "-pix_fmt", "yuv420p", "-r", str(project.fps), "-g", str(project.fps * 2),
             "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-ac", "2", "-movflags", "+faststart",
             "-t", num(total), assets.output]
    return args


def frame_args(project: Project, assets: Assets, time: float, png: str, width: int) -> list[str]:
    inputs, _, masks, texts, layers = _inputs(project, assets, with_music=False)
    args = ["-hide_banner", "-nostdin", "-y", "-loglevel", "error"] + inputs.args
    graph = clipgraph.clip_chains(project, True, False, "", masks, _grades(project, assets), body_statements)
    graph += clipgraph.join_clips(project, True, False)
    graph += _layer_chains(project, layers)
    graph += _effect_chains(project)
    finish = _video_finish(project, assets, texts)
    graph.append(finish[: finish.rindex("[vout]")] + f",scale={width}:-2[vout]")
    last_frame = max(0.0, timeline.duration(project) - 1.0 / project.fps)
    # Seeking the output keeps every filter's timing (captions, speed) exact.
    args += ["-filter_complex", ";".join(graph), "-map", "[vout]", "-ss", num(min(max(time, 0.0), last_frame)),
             "-frames:v", "1", png]
    return args
```

Note on the `frame_args` input numbering: music is skipped (`with_music=False`), which matches the C++ `frameArgs` (masks start right after the clips).

- [ ] **Step 5: Run the tests to verify they pass**

Run: `uv run pytest tests/test_render_graph.py tests/test_render_clips.py -v`
Expected: all passed

- [ ] **Step 6: Commit**

```bash
git add -A
git commit -m "Port effects, body effects, layers, text overlays and audio into the full ffmpeg graph

Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```

---

### Task 13: Probing media and running exports

**Files:**
- Create: `reelcut/media.py`, `reelcut/core/render/prepare.py`, `reelcut/export.py`
- Test: `tests/test_media.py`, `tests/test_export.py`

**Interfaces:**
- Consumes: `graph.Assets`, `graph.export_args`, `graph.frame_args`, `ass.document`, `looks.filter_cube`, `looks.grade_cube`, `fisheye.render`, `timeline`, `model`.
- Produces:
  - `media.MediaInfo(path, duration, width, height, has_video, has_audio, still, video_codec, audio_codec, sample_rate, channels)`; `media.probe(path) -> MediaInfo` (raises `media.MediaError`); `media.clip_from_file(path) -> Clip`
  - `prepare.prepare(project, workdir, accent=DEFAULT_ACCENT, masks=None, output="", encoder="h264_nvenc") -> Assets`
  - `export.ExportError(RuntimeError)`; `export.ExportResult(output, encoder, duration, warnings)`
  - `export.export(project, output, *, accent=DEFAULT_ACCENT, masks=None, encoders=("h264_nvenc", "libx264"), progress=None, timeout=None) -> ExportResult`
  - `export.render_frame(project, time, width=540, *, accent=DEFAULT_ACCENT, masks=None) -> bytes` (PNG)
  - `export.export_photos(project, folder, *, accent=DEFAULT_ACCENT) -> list[str]`

- [ ] **Step 1: Write the failing tests**

`tests/test_media.py`:
```python
import pytest

from reelcut.media import MediaError, clip_from_file, probe


def test_probe_video_photo_and_audio(media):
    v = probe(media["landscape"])
    assert (v.width, v.height, v.has_audio, v.still) == (1280, 720, True, False)
    assert v.duration == pytest.approx(4.0, abs=0.1)
    assert probe(media["silent"]).has_audio is False
    p = probe(media["photo"])
    assert p.still and (p.width, p.height) == (1200, 1600)
    s = probe(media["song"])
    assert s.has_audio and not s.has_video


def test_clip_from_file(media):
    c = clip_from_file(media["landscape"])
    assert c.out == pytest.approx(c.source_duration) and c.audio
    photo = clip_from_file(media["photo"])
    assert photo.still and not photo.audio and photo.out == 2.5 and photo.source_duration == 30.0


def test_missing_file(tmp_path):
    with pytest.raises(MediaError):
        probe(str(tmp_path / "nope.mp4"))
```

`tests/test_export.py`:
```python
import io
import subprocess

import pytest
from PIL import Image

from reelcut.core import constants as C
from reelcut.core import timeline
from reelcut.core.model import Clip, Effect, Placement, Project, Text, Track, Word
from reelcut.export import ExportError, export, export_photos, render_frame
from reelcut.media import clip_from_file, probe


def base_project(media, **clip_kw) -> Project:
    p = Project()
    a = clip_from_file(media["landscape"])
    a.out = 2.0
    for k, v in clip_kw.items():
        setattr(a, k, v)
    b = clip_from_file(media["portrait"])
    b.out = 2.0
    p.clips += [a, b]
    return p


def loudness(path) -> float:
    out = subprocess.run(["ffmpeg", "-hide_banner", "-nostats", "-i", path, "-af", "ebur128", "-f", "null", "-"],
                         capture_output=True, text=True).stderr
    summary = out[out.rindex("Summary:"):]
    return float(summary.split("I:")[1].split("LUFS")[0])


def check_output(path, expected, fps=30):
    info = probe(path)
    assert (info.width, info.height, info.video_codec, info.audio_codec) == (1080, 1920, "h264", "aac")
    assert (info.sample_rate, info.channels) == (48000, 2)
    assert info.duration == pytest.approx(expected, abs=0.15)


@pytest.mark.slow
def test_full_export(media, tmp_path):
    p = base_project(media)
    p.music.path = media["song"]
    p.captions.words = [Word("hello", 0.2, 0.6), Word("world", 0.6, 1.2)]
    p.texts.append(Text(text="Hook!", start=0.0, end=1.5))
    p.texts.append(Text(text="Bend", style="fisheye", start=1.0, end=3.0))
    p.look.filter = "punch"
    p.look.exposure = 0.2
    p.effects.append(Effect("vignette", start=0.5, end=1.5))
    seen = []
    result = export(p, tmp_path / "out.mp4", progress=seen.append)
    check_output(result.output, timeline.duration(p))
    assert loudness(result.output) == pytest.approx(-14.0, abs=1.5)
    assert seen and seen[-1] > 0.9
    assert result.warnings == []


@pytest.mark.slow
@pytest.mark.parametrize("transition", sorted(C.TRANSITIONS))
def test_each_transition(media, tmp_path, transition):
    p = base_project(media, transition=transition)
    result = export(p, tmp_path / "t.mp4")
    check_output(result.output, 3.5)


@pytest.mark.slow
@pytest.mark.parametrize("kind", sorted(C.EFFECTS))
def test_each_effect(media, tmp_path, kind):
    p = base_project(media)
    p.effects.append(Effect(kind, start=0.5, end=2.5))
    check_output(export(p, tmp_path / "e.mp4").output, 4.0)


@pytest.mark.slow
@pytest.mark.parametrize("body", sorted(C.BODY_EFFECTS))
def test_body_effect_with_a_mask(media, tmp_path, body):
    p = base_project(media, body=body)
    result = export(p, tmp_path / "b.mp4", masks={p.clips[0].id: media["mask"]})
    check_output(result.output, 4.0)
    assert result.warnings == []


@pytest.mark.slow
def test_body_effect_without_a_mask_warns_and_renders(media, tmp_path):
    p = base_project(media, body="color-pop")
    result = export(p, tmp_path / "b.mp4")
    assert len(result.warnings) == 1 and "mask" in result.warnings[0]


@pytest.mark.slow
def test_overlay_photo_and_60fps(media, tmp_path):
    p = base_project(media)
    p.fps = 60
    overlay = Track(kind="overlay")
    photo = clip_from_file(media["photo"])
    photo.place = Placement(start=0.5, scale=0.4, x=0.7, y=0.3)
    overlay.items.append(photo)
    p.tracks.append(overlay)
    result = export(p, tmp_path / "o.mp4")
    check_output(result.output, 4.0, fps=60)


@pytest.mark.slow
def test_encoder_fallback(media, tmp_path):
    result = export(base_project(media), tmp_path / "f.mp4", encoders=("no_such_encoder", "libx264"))
    assert result.encoder == "libx264"


@pytest.mark.slow
def test_frame_and_photos(media, tmp_path):
    p = base_project(media)
    png = render_frame(p, 1.0, width=540)
    assert Image.open(io.BytesIO(png)).size == (540, 960)
    files = export_photos(p, tmp_path / "set")
    assert [f.rsplit("/", 1)[1] for f in files] == ["01.jpg", "02.jpg"]
    assert Image.open(files[0]).size == (1080, 1920)


def test_missing_media_is_named(tmp_path):
    p = Project()
    p.clips.append(Clip(str(tmp_path / "gone.mp4"), out=1.0))
    with pytest.raises(ExportError, match="gone.mp4"):
        export(p, tmp_path / "x.mp4")


def test_empty_project(tmp_path):
    with pytest.raises(ExportError, match="no clips"):
        export(Project(), tmp_path / "x.mp4")
```

- [ ] **Step 2: Run them to verify they fail**

Run: `uv run pytest tests/test_media.py tests/test_export.py -v`
Expected: FAIL with `ImportError`

- [ ] **Step 3: Write `media.py`**

`reelcut/media.py`:
```python
"""What a media file holds, from ffprobe."""

from __future__ import annotations

import json
import os
import subprocess
from dataclasses import dataclass

from .core import constants as C
from .core.model import Clip

IMAGE_CODECS = {"png", "mjpeg", "webp", "bmp", "tiff", "gif", "hevc_image", "av1_image", "jpegxl"}


class MediaError(RuntimeError):
    pass


@dataclass
class MediaInfo:
    path: str
    duration: float
    width: int
    height: int
    has_video: bool
    has_audio: bool
    still: bool
    video_codec: str
    audio_codec: str
    sample_rate: int
    channels: int


def probe(path) -> MediaInfo:
    path = os.fspath(path)
    if not os.path.exists(path):
        raise MediaError(f"{path} is missing")
    out = subprocess.run(["ffprobe", "-v", "error", "-print_format", "json", "-show_format", "-show_streams", path],
                         capture_output=True, text=True, timeout=30)
    if out.returncode != 0:
        raise MediaError(f"ffprobe can't read {path}: {out.stderr.strip()}")
    data = json.loads(out.stdout)
    streams = data.get("streams", [])
    # Embedded cover art shows up as a one-frame video stream; it isn't the picture.
    videos = [s for s in streams if s.get("codec_type") == "video" and not s.get("disposition", {}).get("attached_pic")]
    audios = [s for s in streams if s.get("codec_type") == "audio"]
    v = videos[0] if videos else {}
    a = audios[0] if audios else {}
    fmt = data.get("format", {})
    still = bool(v) and (v.get("codec_name") in IMAGE_CODECS and int(v.get("nb_frames", "1") or 1) <= 1
                         or "image2" in fmt.get("format_name", "") or fmt.get("format_name", "").endswith("_pipe"))
    return MediaInfo(path=path, duration=float(fmt.get("duration") or 0.0), width=int(v.get("width") or 0),
                     height=int(v.get("height") or 0), has_video=bool(v), has_audio=bool(a), still=still,
                     video_codec=v.get("codec_name", ""), audio_codec=a.get("codec_name", ""),
                     sample_rate=int(a.get("sample_rate") or 0), channels=int(a.get("channels") or 0))


def clip_from_file(path) -> Clip:
    info = probe(path)
    if not info.has_video:
        raise MediaError(f"{info.path} has no picture")
    if info.still:
        return Clip(os.path.abspath(info.path), in_=0.0, out=C.PHOTO_SECONDS, still=True, audio=False,
                    source_duration=C.MAX_PHOTO_SECONDS, width=info.width, height=info.height)
    return Clip(os.path.abspath(info.path), in_=0.0, out=info.duration, source_duration=info.duration,
                audio=info.has_audio, width=info.width, height=info.height)
```

- [ ] **Step 4: Write `prepare.py`**

`reelcut/core/render/prepare.py`:
```python
"""Writes the small files a render needs into its work folder and says where they are."""

from __future__ import annotations

import shutil
from pathlib import Path

from .. import constants as C
from ..model import Project
from . import ass, fisheye, looks
from .graph import Assets


def prepare(project: Project, workdir, accent: str = C.DEFAULT_ACCENT, masks: dict[str, str] | None = None,
            output: str = "", encoder: str = "h264_nvenc") -> Assets:
    work = Path(workdir)
    assets = Assets(output=output, encoder=encoder, masks=dict(masks or {}))
    if project.captions.words or project.texts:
        (work / "captions.ass").write_text(ass.document(project, accent), encoding="utf-8")
        assets.ass_file = "captions.ass"
    if project.look.lut:
        shutil.copyfile(project.look.lut, work / "look.cube")
        assets.lut_file = "look.cube"
    if project.look.filter and project.look.filter_amount > 0:
        (work / "filter.cube").write_text(looks.filter_cube(project.look.filter, project.look.filter_amount))
        assets.filter_file = "filter.cube"
    if not project.look.grade.is_neutral():
        (work / "grade.cube").write_text(looks.grade_cube(project.look.grade))
        assets.grade_file = "grade.cube"
    for i, clip in enumerate(project.clips):
        if not clip.grade.is_neutral():
            name = f"grade{i}.cube"
            (work / name).write_text(looks.grade_cube(clip.grade))
            assets.clip_grades[clip.id] = name
    for i, text in enumerate(project.texts):
        if text.style == "fisheye" and text.text.strip() and text.end > text.start:
            path = work / f"text{i}.png"
            fisheye.render(text).save(path)
            assets.text_images[text.id] = str(path.resolve())
    return assets
```

- [ ] **Step 5: Write `export.py`**

`reelcut/export.py`:
```python
"""Running ffmpeg for exports, still frames and photo sets, and checking what comes out."""

from __future__ import annotations

import copy
import io
import os
import subprocess
import tempfile
import threading
import time as clock
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

from PIL import Image

from .core import constants as C
from .core import timeline
from .core.model import Project
from .core.render import graph
from .core.render.prepare import prepare
from .media import MediaError, probe


class ExportError(RuntimeError):
    pass


@dataclass
class ExportResult:
    output: str
    encoder: str
    duration: float
    warnings: list[str] = field(default_factory=list)


def _tail(text: str, lines: int = 15) -> str:
    return "\n".join(text.strip().splitlines()[-lines:])


def _check(project: Project) -> None:
    project.validate()
    if not project.clips:
        raise ExportError("The project has no clips.")
    paths = [c.path for c in project.clips + project.overlay_clips()]
    paths += [p for p in (project.music.path, project.look.lut) if p]
    for path in paths:
        if not os.path.exists(path):
            raise ExportError(f"{path} is missing.")


def _usable_masks(project: Project, masks: dict[str, str]) -> tuple[Project, dict[str, str], list[str]]:
    """Body effects render only with a person mask; without one they are left out, with a warning."""
    render = copy.deepcopy(project)
    usable, warnings = {}, []
    for clip in render.clips:
        if not clip.body:
            continue
        mask = masks.get(clip.id)
        if mask and os.path.exists(mask):
            usable[clip.id] = mask
        else:
            warnings.append(f"{os.path.basename(clip.path)}: body effect skipped (no person mask yet)")
            clip.body = None
    return render, usable, warnings


def run_ffmpeg(args: list[str], cwd, expected: float = 0.0, progress: Callable[[float], None] | None = None,
               timeout: float | None = None) -> tuple[bool, str]:
    """Runs ffmpeg, reporting progress from -progress pipe:1. Returns (ok, stderr)."""
    proc = subprocess.Popen(["ffmpeg", *args], cwd=cwd, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                            text=True, bufsize=1)
    errors: list[str] = []
    reader = threading.Thread(target=lambda: errors.extend(proc.stderr), daemon=True)
    reader.start()
    deadline = clock.monotonic() + (timeout or max(120.0, expected * 30.0))
    for line in proc.stdout:
        if progress and expected > 0 and line.startswith("out_time_us="):
            try:
                progress(min(max(int(line.split("=", 1)[1]) / 1e6 / expected, 0.0), 1.0))
            except ValueError:
                pass
        if clock.monotonic() > deadline:
            proc.kill()
            break
    try:
        proc.wait(timeout=max(1.0, deadline - clock.monotonic()))
    except subprocess.TimeoutExpired:
        proc.kill()
        proc.wait()
    reader.join(timeout=5)
    timed_out = clock.monotonic() > deadline
    text = "".join(errors) + ("\nffmpeg took too long and was stopped." if timed_out else "")
    return proc.returncode == 0 and not timed_out, text


def export(project: Project, output, *, accent: str = C.DEFAULT_ACCENT, masks: dict[str, str] | None = None,
           encoders: tuple[str, ...] = ("h264_nvenc", "libx264"), progress: Callable[[float], None] | None = None,
           timeout: float | None = None) -> ExportResult:
    _check(project)
    render, usable, warnings = _usable_masks(project, masks or {})
    total = timeline.duration(render)
    output = os.path.abspath(output)
    Path(output).parent.mkdir(parents=True, exist_ok=True)
    errors = ""
    with tempfile.TemporaryDirectory(prefix="reelcut-export-") as work:
        assets = prepare(render, work, accent, usable, output)
        # Not every NVIDIA setup can encode (drivers, sessions in use); the CPU always can.
        for encoder in encoders:
            assets.encoder = encoder
            ok, errors = run_ffmpeg(graph.export_args(render, assets), work, total, progress, timeout)
            if ok:
                _verify(output, total)
                return ExportResult(output, encoder, total, warnings)
    Path(output).unlink(missing_ok=True)
    raise ExportError("Export failed:\n" + _tail(errors))


def _verify(output: str, total: float) -> None:
    try:
        info = probe(output)
    except MediaError as e:
        raise ExportError(f"Export produced no readable file: {e}") from None
    if (info.width, info.height) != (C.WIDTH, C.HEIGHT) or not info.has_audio:
        raise ExportError(f"Export produced a {info.width}×{info.height} file (audio: {info.has_audio}).")
    if abs(info.duration - total) > 0.15:
        raise ExportError(f"Export produced {info.duration:.2f} s, expected {total:.2f} s.")


def render_frame(project: Project, time: float, width: int = 540, *, accent: str = C.DEFAULT_ACCENT,
                 masks: dict[str, str] | None = None) -> bytes:
    _check(project)
    render, usable, _ = _usable_masks(project, masks or {})
    with tempfile.TemporaryDirectory(prefix="reelcut-frame-") as work:
        assets = prepare(render, work, accent, usable)
        ok, errors = run_ffmpeg(graph.frame_args(render, assets, time, "frame.png", width), work, timeout=120)
        png = Path(work) / "frame.png"
        if not ok or not png.exists():
            raise ExportError("Rendering the frame failed:\n" + _tail(errors))
        return png.read_bytes()


def export_photos(project: Project, folder, *, accent: str = C.DEFAULT_ACCENT) -> list[str]:
    still = copy.deepcopy(project)
    for clip in still.clips:
        clip.motion = "none"  # a photo post doesn't move
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    starts = timeline.clip_starts(still.clips)
    files = []
    for i, clip in enumerate(still.clips):
        # Late enough for text to have finished its entrance.
        png = render_frame(still, starts[i] + min(0.4, clip.duration / 2), C.WIDTH, accent=accent)
        path = folder / f"{i + 1:02d}.jpg"
        Image.open(io.BytesIO(png)).convert("RGB").save(path, "JPEG", quality=95)
        files.append(str(path))
    return files
```

- [ ] **Step 6: Run the fast tests**

Run: `uv run pytest tests/test_media.py tests/test_export.py -m "not slow" -v`
Expected: all passed

- [ ] **Step 7: Run the slow render tests**

Run: `uv run pytest tests/test_export.py -m slow -v`
Expected: all passed (about 35 renders, a few minutes). If a transition or effect fails, read the ffmpeg error in the `ExportError` message, compare the generated chain with the C++ source (`~/reelcut/src/exportgraph.cpp`, `effects.cpp`), fix the port and re-run only that case with `-k`.

- [ ] **Step 8: Commit**

```bash
git add -A
git commit -m "Add media probing and the export runner with NVENC fallback, frames and photo sets

Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```

---

### Task 14: Importing old C++ projects

**Files:**
- Create: `reelcut/core/importer.py`
- Test: `tests/test_importer.py`

**Interfaces:**
- Consumes: `model.*`, `constants`, `projectfile.save`, `projectfile.is_old_format`.
- Produces: `convert_old(data: dict, base_dir) -> Project` (clamps like the C++ loader did, so the result validates); `import_file(old_path, new_path=None, force=False) -> Path` (default new path `<stem>.v2.reel` next to the old file; refuses to overwrite unless `force`; never writes the old file).

- [ ] **Step 1: Write the failing tests**

`tests/test_importer.py`:
```python
import json
import os
from pathlib import Path

import pytest

from reelcut.core import projectfile
from reelcut.core.importer import convert_old, import_file

OLD = {
    "version": 1,
    "clips": [
        {"path": "a.mp4", "in": 0, "out": 3, "speed": 1, "zoom": 1, "panX": 0, "panY": 0, "width": 1920,
         "height": 1080, "audio": True, "sourceDuration": 10, "still": False, "motion": "none",
         "transition": "dissolve", "transitionSeconds": 0.5, "body": "", "bodyAmount": 0.8},
        {"path": "p.png", "in": 0, "out": 2.5, "speed": 1, "still": True, "audio": True, "motion": "zoom-in",
         "sourceDuration": 30, "width": 1200, "height": 1600, "grade": {"contrast": 1.4}},
    ],
    "layers": [
        {"path": "c.mp4", "in": 0, "out": 2, "sourceDuration": 5, "start": 1, "scale": 0.5, "x": 0.3, "y": 0.3,
         "row": 1, "transition": "dissolve"},
        {"path": "c.mp4", "in": 0, "out": 2, "sourceDuration": 5, "start": 0, "scale": 1.5, "x": 0.5, "y": 0.5, "row": 0},
    ],
    "music": {"path": "", "volume": 0.35, "offset": 0, "duck": True},
    "overlays": [
        {"text": "Hook", "start": 0, "end": 2, "x": 0.5, "y": 1.3, "size": 300, "animation": "pop",
         "style": "plain", "fill": "#ffff0000", "font": "", "bold": -1, "outlineWidth": -1,
         "shadowDistance": 4, "letterSpacing": 5, "align": "left"},
    ],
    "effects": [{"kind": "shake", "start": 1, "end": 2, "intensity": 0.6, "speed": 0.5},
                {"kind": "future-thing", "start": 0, "end": 1}],
    "words": [{"text": "hi", "start": 0.1, "end": 0.4}],
    "captionStyle": "pop", "captionX": 0.5, "captionY": 0.7, "captionAuto": False, "captionScale": 3,
    "look": {"exposure": 0.1, "contrast": 0, "saturation": 0, "temperature": 0, "lut": "", "filter": "mint",
             "filterAmount": 0.5, "grade": {"lift": {"x": 0.9, "y": 0.9, "master": 0}}},
    "platform": "tiktok",
    "post": {"caption": "cap", "hashtags": "#a"},
}


def test_convert_maps_everything_and_validates(tmp_path):
    p = convert_old(OLD, tmp_path)
    p.validate()
    a, photo = p.clips
    assert a.path == str(tmp_path / "a.mp4") and a.transition == "dissolve"
    assert photo.still and photo.audio is False and photo.grade.contrast == 1.4
    assert [len(t.items) for t in p.tracks] == [2, 1, 1]
    row0, row1 = p.tracks[1].items[0], p.tracks[2].items[0]
    assert row0.place.scale == 1.0 and row1.place.start == 1.0 and row1.transition is None
    text = p.texts[0]
    assert (text.y, text.size, text.fill, text.letter_spacing, text.align) == (1.0, 200, "#FF0000FF", 5.0, "left")
    assert text.bold is None and text.outline_width is None and text.shadow_distance == 4.0
    assert [e.kind for e in p.effects] == ["shake"]
    assert p.captions.style == "pop" and p.captions.scale == 2.0 and p.captions.auto is False
    assert p.look.filter == "mint" and p.music.path is None
    assert abs(p.look.grade.lift.x ** 2 + p.look.grade.lift.y ** 2 - 1.0) < 1e-9
    assert p.post.platform == "tiktok" and p.post.caption == "cap"


def test_import_file_writes_new_and_keeps_old(tmp_path):
    old = tmp_path / "my.reel"
    old.write_text(json.dumps(OLD))
    before = old.read_text()
    new = import_file(old)
    assert new == tmp_path / "my.v2.reel"
    assert old.read_text() == before
    assert projectfile.load(new).clips[0].path == str(tmp_path / "a.mp4")
    with pytest.raises(FileExistsError):
        import_file(old)
    import_file(old, force=True)


def test_real_projects_convert(tmp_path):
    found = [p for p in Path.home().joinpath("Videos").rglob("*.reel")][:30] if Path.home().joinpath("Videos").exists() else []
    if not found:
        pytest.skip("no old projects on this machine")
    for path in found:
        data = json.loads(path.read_text())
        if not projectfile.is_old_format(data):
            continue
        convert_old(data, path.parent).validate()
```

- [ ] **Step 2: Run them to verify they fail**

Run: `uv run pytest tests/test_importer.py -v`
Expected: FAIL with `ImportError`

- [ ] **Step 3: Write the module**

`reelcut/core/importer.py`:
```python
"""Converts projects saved by the C++ Reelcut into schema-1 projects.

Old files could hold out-of-range values (the C++ loader clamped them), so this
is the one place that clamps. Paths are resolved against the old file's folder.
"""

from __future__ import annotations

import json
import math
import os
from pathlib import Path

from . import constants as C
from . import projectfile
from .model import (Captions, Clip, Effect, Grade, Look, Music, Placement, Post, Project, Text, Track, Wheel,
                    Word)


def _num(value, default: float) -> float:
    try:
        v = float(value)
    except (TypeError, ValueError):
        return default
    return v if math.isfinite(v) else default


def _clamp(value, lo: float, hi: float, default: float) -> float:
    return min(max(_num(value, default), lo), hi)


def _path(value, base: Path) -> str | None:
    if not value:
        return None
    return value if os.path.isabs(value) else os.path.normpath(base / value)


def _wheel(o) -> Wheel:
    o = o if isinstance(o, dict) else {}
    w = Wheel(_clamp(o.get("x"), -1, 1, 0), _clamp(o.get("y"), -1, 1, 0), _clamp(o.get("master"), -1, 1, 0))
    r = math.hypot(w.x, w.y)
    if r > 1.0:
        w.x, w.y = w.x / r, w.y / r
    return w


def _grade(o) -> Grade:
    o = o if isinstance(o, dict) else {}
    return Grade(lift=_wheel(o.get("lift")), gamma=_wheel(o.get("gamma")), gain=_wheel(o.get("gain")),
                 offset=_wheel(o.get("offset")), contrast=_clamp(o.get("contrast"), 0, 2, 1.0),
                 pivot=_clamp(o.get("pivot"), 0, 1, 0.435), saturation=_clamp(o.get("saturation"), 0, 2, 1.0),
                 hue=_clamp(o.get("hue"), -180, 180, 0.0), temperature=_clamp(o.get("temperature"), -1, 1, 0.0),
                 tint=_clamp(o.get("tint"), -1, 1, 0.0))


def _clip(o: dict, base: Path) -> Clip | None:
    c = Clip(_path(o.get("path"), base) or "")
    c.in_ = max(0.0, _num(o.get("in"), 0.0))
    c.out = _num(o.get("out"), 0.0)
    c.speed = _clamp(o.get("speed"), 0.25, 4.0, 1.0)
    c.zoom = _clamp(o.get("zoom"), 1.0, 3.0, 1.0)
    c.pan_x, c.pan_y = _clamp(o.get("panX"), -1, 1, 0), _clamp(o.get("panY"), -1, 1, 0)
    c.width, c.height = max(0, int(_num(o.get("width"), 0))), max(0, int(_num(o.get("height"), 0)))
    c.audio = bool(o.get("audio", True))
    c.source_duration = max(0.0, _num(o.get("sourceDuration"), c.out))
    c.still = bool(o.get("still", False))
    c.motion = o.get("motion") if o.get("motion") in C.MOTIONS else "none"
    c.transition = o.get("transition") if o.get("transition") in C.TRANSITIONS else None
    c.transition_seconds = _clamp(o.get("transitionSeconds"), C.TRANSITION_MIN_SECONDS, C.TRANSITION_MAX_SECONDS,
                                  C.TRANSITION_DEFAULT_SECONDS)
    c.body = o.get("body") if o.get("body") in C.BODY_EFFECTS else None
    c.body_amount = _clamp(o.get("bodyAmount"), 0, 1, 0.8)
    c.grade = _grade(o.get("grade"))
    if c.still:
        c.audio, c.speed, c.source_duration = False, 1.0, C.MAX_PHOTO_SECONDS
        c.out = min(c.out, c.in_ + C.MAX_PHOTO_SECONDS)
    elif c.source_duration > c.in_:
        c.out = min(c.out, c.source_duration)
    if not c.path or c.out - c.in_ < C.MIN_CLIP_SECONDS:
        return None
    return c


def _color(value) -> str | None:
    """Qt's #AARRGGBB (or #RRGGBB) → #RRGGBBAA (or #RRGGBB)."""
    if not isinstance(value, str) or not value.startswith("#"):
        return None
    h = value[1:]
    if len(h) == 8:
        return f"#{h[2:8]}{h[0:2]}".upper()
    if len(h) == 6:
        return f"#{h}".upper()
    return None


def _text(o: dict) -> Text:
    t = Text(text=str(o.get("text", "")))
    t.start = max(0.0, _num(o.get("start"), 0.0))
    t.end = max(t.start + 0.1, _num(o.get("end"), t.start + 3.0))
    t.x, t.y = _clamp(o.get("x"), 0, 1, 0.5), _clamp(o.get("y"), 0, 1, 0.2)
    t.size = int(_clamp(o.get("size"), 40, 200, 96))
    t.animation = o.get("animation") if o.get("animation") in C.ANIMATIONS else "pop"
    t.style = "fisheye" if o.get("style") == "fisheye" else "plain"
    t.bulge = _clamp(o.get("bulge"), 0, 1, 0.6)
    t.fill, t.outline = _color(o.get("fill")), _color(o.get("outline"))
    t.shadow, t.box = _color(o.get("shadow")), _color(o.get("box"))
    t.font = o.get("font") or None
    bold = int(_num(o.get("bold"), -1))
    t.bold = None if bold < 0 else bold == 1
    t.italic = bool(o.get("italic", False))
    ow, sd = _num(o.get("outlineWidth"), -1), _num(o.get("shadowDistance"), -1)
    t.outline_width = None if ow < 0 else min(ow, 30.0)
    t.shadow_distance = None if sd < 0 else min(sd, 30.0)
    spacing = _clamp(o.get("letterSpacing"), -20, 60, 0.0)
    spacing_default = bool(o.get("spacingDefault", spacing == 0))
    t.letter_spacing = None if spacing_default else spacing
    t.no_shadow = bool(o.get("noShadow", False))
    t.thickness = _clamp(o.get("thickness"), 0, 20, 0.0)
    t.align = o.get("align") if o.get("align") in C.ALIGNS else "center"
    return t


def convert_old(data: dict, base_dir) -> Project:
    base = Path(base_dir)
    p = Project()
    p.clips.extend(c for c in (_clip(o, base) for o in data.get("clips", [])) if c)

    rows: dict[int, list[Clip]] = {}
    for k, o in enumerate(data.get("layers", [])):
        c = _clip(o, base)
        if not c:
            continue
        c.transition, c.body, c.motion, c.grade = None, None, "none", Grade()
        c.place = Placement(start=_clamp(o.get("start"), 0, C.MAX_START_SECONDS, 0.0),
                            scale=_clamp(o.get("scale"), 0.1, 1.0, 1.0),
                            x=_clamp(o.get("x"), 0, 1, 0.5), y=_clamp(o.get("y"), 0, 1, 0.5))
        rows.setdefault(max(0, int(_num(o.get("row"), k))), []).append(c)
    for row in sorted(rows):
        tracks: list[Track] = []
        for clip in sorted(rows[row], key=lambda c: c.place.start):
            end = clip.place.start + clip.duration
            home = next((t for t in tracks if all(end <= x.place.start or clip.place.start >= x.place.start + x.duration
                                                   for x in t.items)), None)
            if home is None:
                home = Track(kind="overlay")
                tracks.append(home)
            home.items.append(clip)
        p.tracks.extend(tracks)

    m = data.get("music", {}) or {}
    p.music = Music(path=_path(m.get("path"), base), volume=_clamp(m.get("volume"), 0, 2, 0.35),
                    offset=max(0.0, _num(m.get("offset"), 0.0)), duck=bool(m.get("duck", True)))
    p.texts = [_text(o) for o in data.get("overlays", [])]
    for o in data.get("effects", []):
        if o.get("kind") not in C.EFFECTS:
            continue  # from a newer version; dropped rather than kept broken
        start = max(0.0, _num(o.get("start"), 0.0))
        p.effects.append(Effect(kind=o["kind"], start=start,
                                end=max(start + C.MIN_CLIP_SECONDS, _num(o.get("end"), start + C.EFFECT_DEFAULT_SECONDS)),
                                intensity=_clamp(o.get("intensity"), 0, 1, 0.6), speed=_clamp(o.get("speed"), 0, 1, 0.5)))
    words = []
    for o in data.get("words", []):
        start = max(0.0, _num(o.get("start"), 0.0))
        words.append(Word(str(o.get("text", "")), start, max(start, _num(o.get("end"), start))))
    defaults = Captions()
    p.captions = Captions(words=words,
                          style=data.get("captionStyle") if data.get("captionStyle") in C.CAPTION_STYLES else "highlight",
                          x=_clamp(data.get("captionX"), 0, 1, defaults.x), y=_clamp(data.get("captionY"), 0, 1, defaults.y),
                          scale=_clamp(data.get("captionScale"), 0.5, 2.0, 1.0), auto=bool(data.get("captionAuto", True)))
    l = data.get("look", {}) or {}
    p.look = Look(exposure=_clamp(l.get("exposure"), -1, 1, 0), contrast=_clamp(l.get("contrast"), -1, 1, 0),
                  saturation=_clamp(l.get("saturation"), -1, 1, 0), temperature=_clamp(l.get("temperature"), -1, 1, 0),
                  lut=_path(l.get("lut"), base), filter=l.get("filter") if l.get("filter") in C.FILTERS else None,
                  filter_amount=_clamp(l.get("filterAmount"), 0, 1, 1.0), grade=_grade(l.get("grade")))
    post = data.get("post", {}) or {}
    platform = data.get("platform")
    p.post = Post(caption=str(post.get("caption", "")), hashtags=str(post.get("hashtags", "")),
                  platform=platform if platform in C.PLATFORMS else "instagram")
    return p


def import_file(old_path, new_path=None, force: bool = False) -> Path:
    old_path = Path(old_path).resolve()
    data = json.loads(old_path.read_text(encoding="utf-8"))
    if not isinstance(data, dict) or not projectfile.is_old_format(data):
        raise ValueError(f"{old_path} is not an old Reelcut project")
    new_path = Path(new_path).resolve() if new_path else old_path.with_name(old_path.stem + ".v2.reel")
    if new_path.exists() and not force:
        raise FileExistsError(f"{new_path} already exists (use --force to replace it)")
    projectfile.save(convert_old(data, old_path.parent), new_path)
    return new_path
```

- [ ] **Step 4: Run the tests to verify they pass**

Run: `uv run pytest tests/test_importer.py -v`
Expected: 3 passed (the real-projects test converts the `.reel` files under `~/Videos`). If a real project fails validation, the error names the field: add the missing clamp to the importer, never relax the model.

- [ ] **Step 5: Commit**

```bash
git add -A
git commit -m "Import old C++ projects into the new schema

Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```

---

### Task 15: The `reelcut` command

**Files:**
- Modify: `reelcut/cli.py` (replace the whole file)
- Modify: `tests/test_cli.py` (append tests)

**Interfaces:**
- Consumes: `projectfile.load/save`, `importer.import_file`, `media.clip_from_file/probe`, `export.export/render_frame/export_photos`, `ops.add_clips`, `edits.History`.
- Produces: subcommands
  - `reelcut new PROJECT.reel CLIP...` (creates a project from media files)
  - `reelcut export PROJECT.reel OUT.mp4 [--json] [--accent #RRGGBB] [--cpu]`
  - `reelcut frame PROJECT.reel SECONDS OUT.png [--width N]`
  - `reelcut photos PROJECT.reel FOLDER`
  - `reelcut import OLD.reel [NEW.reel] [--force]`
  - `reelcut probe FILE`
  - Exit code 0 on success, 1 on any failure. With `--json`, export prints one line: `{"ok": true, "output": ..., "encoder": ..., "duration": ..., "warnings": [...]}` or `{"ok": false, "error": ...}`. Errors go to stderr as `reelcut: <message>`.

- [ ] **Step 1: Append the failing tests**

Add to `tests/test_cli.py`:
```python
import json

import pytest

from reelcut.core import projectfile


def test_new_and_probe(media, tmp_path, capsys):
    reel = tmp_path / "p.reel"
    assert main(["new", str(reel), media["landscape"], media["photo"]]) == 0
    p = projectfile.load(reel)
    assert len(p.clips) == 2 and p.clips[1].still
    assert main(["probe", media["landscape"]]) == 0
    assert '"width": 1280' in capsys.readouterr().out


def test_export_errors_are_reported_as_json(tmp_path, capsys):
    reel = tmp_path / "empty.reel"
    from reelcut.core.model import Project
    projectfile.save(Project(), reel)
    assert main(["export", str(reel), str(tmp_path / "o.mp4"), "--json"]) == 1
    line = json.loads(capsys.readouterr().out.strip().splitlines()[-1])
    assert line == {"ok": False, "error": "The project has no clips."}


def test_import_command(tmp_path):
    old = tmp_path / "old.reel"
    old.write_text(json.dumps({"version": 1, "clips": [], "layers": []}))
    assert main(["import", str(old)]) == 0
    assert (tmp_path / "old.v2.reel").exists()
    assert main(["import", str(old)]) == 1


@pytest.mark.slow
def test_export_command(media, tmp_path, capsys):
    reel = tmp_path / "p.reel"
    main(["new", str(reel), media["portrait"]])
    capsys.readouterr()
    assert main(["export", str(reel), str(tmp_path / "o.mp4"), "--json"]) == 0
    line = json.loads(capsys.readouterr().out.strip())
    assert line["ok"] and line["duration"] == pytest.approx(4.0, abs=0.05)
    assert main(["frame", str(reel), "1", str(tmp_path / "f.png")]) == 0
    assert (tmp_path / "f.png").stat().st_size > 1000
```

- [ ] **Step 2: Run them to verify they fail**

Run: `uv run pytest tests/test_cli.py -m "not slow" -v`
Expected: FAIL (`new` is not a known command)

- [ ] **Step 3: Replace `reelcut/cli.py`**

```python
"""The reelcut command."""

from __future__ import annotations

import argparse
import dataclasses
import json
import sys
from pathlib import Path

from . import __version__
from .core import ops, projectfile
from .core import constants as C
from .core.edits import History
from .core.importer import import_file
from .core.model import Project, ValidationError
from .export import ExportError, export, export_photos, render_frame
from .media import MediaError, clip_from_file, probe


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="reelcut", description="Make vertical reels.")
    parser.add_argument("--version", action="store_true", help="print the version and exit")
    sub = parser.add_subparsers(dest="command")

    p = sub.add_parser("new", help="make a project from media files")
    p.add_argument("project")
    p.add_argument("clips", nargs="+")

    p = sub.add_parser("export", help="render a project to an MP4 without the window")
    p.add_argument("project")
    p.add_argument("output")
    p.add_argument("--json", action="store_true", help="print one JSON line for scripts")
    p.add_argument("--accent", default=C.DEFAULT_ACCENT, help="caption highlight color")
    p.add_argument("--cpu", action="store_true", help="encode with libx264 only")

    p = sub.add_parser("frame", help="render one frame to a PNG")
    p.add_argument("project")
    p.add_argument("seconds", type=float)
    p.add_argument("output")
    p.add_argument("--width", type=int, default=540)

    p = sub.add_parser("photos", help="export one 1080x1920 JPG per clip (TikTok photo posts)")
    p.add_argument("project")
    p.add_argument("folder")

    p = sub.add_parser("import", help="convert a project from the old C++ Reelcut")
    p.add_argument("old")
    p.add_argument("new", nargs="?")
    p.add_argument("--force", action="store_true")

    p = sub.add_parser("probe", help="show what a media file holds")
    p.add_argument("file")
    return parser


def _fail(message: str, as_json: bool = False) -> int:
    if as_json:
        print(json.dumps({"ok": False, "error": message}))
    print(f"reelcut: {message}", file=sys.stderr)
    return 1


def _new(args) -> int:
    history = History(Project())
    history.apply(ops.add_clips(history.project, [clip_from_file(c) for c in args.clips]))
    projectfile.save(history.project, args.project)
    print(f"Made {args.project} with {len(args.clips)} clip(s)")
    return 0


def _export(args) -> int:
    project = projectfile.load(args.project)
    encoders = ("libx264",) if args.cpu else ("h264_nvenc", "libx264")
    result = export(project, args.output, accent=args.accent, encoders=encoders)
    for warning in result.warnings:
        print(f"reelcut: warning: {warning}", file=sys.stderr)
    if args.json:
        print(json.dumps({"ok": True, "output": result.output, "encoder": result.encoder,
                          "duration": round(result.duration, 3), "warnings": result.warnings}))
    else:
        print(f"Exported {result.output} ({result.encoder})")
    return 0


def _frame(args) -> int:
    Path(args.output).write_bytes(render_frame(projectfile.load(args.project), args.seconds, args.width))
    return 0


def _photos(args) -> int:
    for path in export_photos(projectfile.load(args.project), args.folder):
        print(path)
    return 0


def _import(args) -> int:
    print(f"Wrote {import_file(args.old, args.new, args.force)}")
    return 0


def _probe(args) -> int:
    print(json.dumps(dataclasses.asdict(probe(args.file)), indent=1))
    return 0


COMMANDS = {"new": _new, "export": _export, "frame": _frame, "photos": _photos, "import": _import, "probe": _probe}


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(sys.argv[1:] if argv is None else argv)
    if args.version:
        print(f"reelcut {__version__}")
        return 0
    if not args.command:
        parser.print_help()
        return 0
    as_json = getattr(args, "json", False)
    try:
        return COMMANDS[args.command](args)
    except (ValidationError, ExportError, MediaError, FileExistsError, ValueError, OSError) as e:
        return _fail(str(e), as_json)


if __name__ == "__main__":
    raise SystemExit(main())
```

- [ ] **Step 4: Run all CLI tests**

Run: `uv run pytest tests/test_cli.py -v`
Expected: all passed (including the slow export test)

- [ ] **Step 5: Commit**

```bash
git add -A
git commit -m "Add the reelcut CLI: new, export, frame, photos, import, probe

Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```

---

### Task 16: Parity with the C++ export

**Files:**
- Create: `tests/test_parity.py`

**Interfaces:**
- Consumes: `importer.convert_old`, `export.export`, the C++ binary at `/home/jp/reelcut/build/reelcut` (skip the test if it's missing).
- Produces: a slow test that renders the same old-format project with both apps and requires matching duration, loudness within 1 LU, and whole-video SSIM ≥ 0.95.

- [ ] **Step 1: Write the parity test**

`tests/test_parity.py`:
```python
"""The Python export must look and sound like the C++ one for the same project."""

import json
import os
import subprocess

import pytest

from reelcut.core.importer import convert_old
from reelcut.export import export
from reelcut.media import probe

CPP = "/home/jp/reelcut/build/reelcut"


def ssim(a, b) -> float:
    out = subprocess.run(["ffmpeg", "-hide_banner", "-nostats", "-i", a, "-i", b,
                          "-lavfi", "[0:v][1:v]ssim", "-f", "null", "-"], capture_output=True, text=True).stderr
    return float(out.rsplit("All:", 1)[1].split()[0])


def loudness(path) -> float:
    out = subprocess.run(["ffmpeg", "-hide_banner", "-nostats", "-i", path, "-af", "ebur128", "-f", "null", "-"],
                         capture_output=True, text=True).stderr
    return float(out[out.rindex("Summary:"):].split("I:")[1].split("LUFS")[0])


def old_project(media) -> dict:
    clip = lambda path, out, **kw: {"path": path, "in": 0, "out": out, "speed": 1, "zoom": 1, "panX": 0,
                                    "panY": 0, "audio": True, "sourceDuration": 4, "still": False,
                                    "motion": "none", **kw}
    l = probe(media["landscape"])
    p = probe(media["portrait"])
    return {
        "version": 1,
        "clips": [clip(media["landscape"], 2.5, width=l.width, height=l.height, transition="iris",
                       transitionSeconds=0.5, zoom=1.3, panX=0.4),
                  clip(media["portrait"], 2.5, width=p.width, height=p.height, speed=1.5)],
        "layers": [clip(media["portrait"], 1.5, width=p.width, height=p.height, start=0.5, scale=0.4,
                        x=0.75, y=0.25, row=0)],
        "music": {"path": media["song"], "volume": 0.4, "offset": 1.0, "duck": True},
        "overlays": [{"text": "Parity check", "start": 0.2, "end": 2.5, "x": 0.5, "y": 0.2, "size": 96,
                      "animation": "fade", "style": "plain"}],
        "effects": [{"kind": "vignette", "start": 1.0, "end": 3.0, "intensity": 0.7, "speed": 0.5}],
        "words": [{"text": "one", "start": 0.3, "end": 0.7}, {"text": "two", "start": 0.7, "end": 1.2}],
        "captionStyle": "bold",
        "look": {"exposure": 0.1, "contrast": 0.2, "saturation": 0.1, "temperature": 0.2, "lut": "",
                 "filter": "golden-hour", "filterAmount": 0.8, "grade": {"gain": {"x": 0.2, "y": 0.1, "master": 0.1}}},
        "platform": "instagram",
    }


@pytest.mark.slow
@pytest.mark.skipif(not os.access(CPP, os.X_OK), reason="the C++ Reelcut build is not here")
def test_matches_the_cpp_export(media, tmp_path):
    data = old_project(media)
    old = tmp_path / "old.reel"
    old.write_text(json.dumps(data))
    cpp_out, py_out = str(tmp_path / "cpp.mp4"), str(tmp_path / "py.mp4")
    env = {**os.environ, "QT_QPA_PLATFORM": "offscreen"}
    run = subprocess.run([CPP, "export", str(old), cpp_out, "--json"], capture_output=True, text=True,
                         env=env, timeout=600)
    assert run.returncode == 0, run.stderr
    export(convert_old(data, tmp_path), py_out)
    assert probe(py_out).duration == pytest.approx(probe(cpp_out).duration, abs=0.05)
    assert loudness(py_out) == pytest.approx(loudness(cpp_out), abs=1.0)
    assert ssim(py_out, cpp_out) >= 0.95
```

- [ ] **Step 2: Run it**

Run: `uv run pytest tests/test_parity.py -v`
Expected: PASS. If SSIM is low, render single frames from both (`ffmpeg -ss T -i cpp.mp4 -frames:v 1 a.png`, same for py.mp4), view them with the Read tool and find which layer differs (framing, transition, look, text). Fix the port, not the threshold.

- [ ] **Step 3: Run the whole suite**

Run: `uv run pytest -v`
Expected: everything passes. Also run `uv run pytest -m "not slow"` and check it finishes in under 30 s.

- [ ] **Step 4: Commit**

```bash
git add -A
git commit -m "Add a parity test against the C++ export

Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```
