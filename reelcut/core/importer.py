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


# Safe zones (left, right, bottom) from the C++ platform table, src/posting.cpp.
_SAFE_ZONES = {"instagram": (40, 1080 - 130, 1920 - 420), "facebook": (65, 1080 - 120, 1920 - 670),
               "youtube": (48, 1080 - 190, 1920 - 520), "tiktok": (40, 1080 - 150, 1920 - 480)}


def _caption_home(platform: str) -> tuple[float, float]:
    """Project::captionHome in src/project.cpp: x = safe-zone centre, y = 190px above its bottom."""
    left, right, bottom = _SAFE_ZONES[platform]
    return (left + right) / 2 / 1080.0, (bottom - 190) / 1920.0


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
    base = Path(os.path.abspath(base_dir))  # media paths come out absolute even for a relative base_dir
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
    post = data.get("post", {}) or {}
    platform = data.get("platform")
    platform = platform if platform in C.PLATFORMS else "instagram"
    cx, cy = _clamp(data.get("captionX"), 0, 1, defaults.x), _clamp(data.get("captionY"), 0, 1, defaults.y)
    # Like project.cpp: files from before captionAuto count as never moved when
    # still on the old fixed default; auto captions sit at the platform's home.
    auto = bool(data["captionAuto"]) if "captionAuto" in data else (
        math.isclose(cx, 0.5, rel_tol=1e-12) and math.isclose(cy, 0.68, rel_tol=1e-12))
    if auto:
        cx, cy = _caption_home(platform)
    p.captions = Captions(words=words,
                          style=data.get("captionStyle") if data.get("captionStyle") in C.CAPTION_STYLES else "highlight",
                          x=cx, y=cy, scale=_clamp(data.get("captionScale"), 0.5, 2.0, 1.0), auto=auto)
    l = data.get("look", {}) or {}
    p.look = Look(exposure=_clamp(l.get("exposure"), -1, 1, 0), contrast=_clamp(l.get("contrast"), -1, 1, 0),
                  saturation=_clamp(l.get("saturation"), -1, 1, 0), temperature=_clamp(l.get("temperature"), -1, 1, 0),
                  lut=_path(l.get("lut"), base), filter=l.get("filter") if l.get("filter") in C.FILTERS else None,
                  filter_amount=_clamp(l.get("filterAmount"), 0, 1, 1.0), grade=_grade(l.get("grade")))
    p.post = Post(caption=str(post.get("caption", "")), hashtags=str(post.get("hashtags", "")),
                  platform=platform if platform in C.PLATFORMS else "instagram")
    return p


def import_file(old_path, new_path=None, force: bool = False) -> Path:
    old_path = Path(old_path).resolve()
    data = json.loads(old_path.read_text(encoding="utf-8"))
    if not isinstance(data, dict) or not projectfile.is_old_format(data):
        raise ValueError(f"{old_path} is not an old Reelcut project")
    new_path = Path(new_path).resolve() if new_path else old_path.with_name(old_path.stem + ".v2.reel")
    if new_path == old_path or (new_path.exists() and new_path.samefile(old_path)):
        raise ValueError(f"refusing to overwrite the old project {old_path}")
    if new_path.exists() and not force:
        raise FileExistsError(f"{new_path} already exists (use --force to replace it)")
    projectfile.save(convert_old(data, old_path.parent), new_path)
    return new_path
