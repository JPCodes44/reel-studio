"""Checks a reel before rendering. Errors block the render; warnings show in the window."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from ..core import constants as C
from ..core import timeline
from ..core.importer import _SAFE_ZONES
from ..core.model import ValidationError as ProjectError
from ..media import MediaError, MediaInfo
from .convert import ConvertError, Probe, to_project
from .probecache import cached_probe
from .spec import ReelSpec, caption_text
from .workspace import WorkspaceError, media_path, reel_dir

MAX_SECONDS = {"instagram": 180.0, "facebook": 90.0, "youtube": 180.0, "tiktok": 600.0}
MIN_SECONDS = 3.0
CAPTION_LIMIT = {"instagram": 2200, "facebook": 5000, "youtube": 5000, "tiktok": 2200}
HASHTAG_LIMIT = {"instagram": ("error", 30), "youtube": ("warning", 15)}
SAFE_TOP = 220  # px kept clear of the status bar and top tabs on every platform
CHAR_WIDTH = 0.55  # average glyph width as a fraction of the font size
LINE_HEIGHT = 1.25


@dataclass(frozen=True)
class Issue:
    level: Literal["error", "warning"]
    where: str
    message: str

    def __str__(self) -> str:
        return f"{self.where}: {self.message}"

    def as_dict(self) -> dict[str, str]:
        return {"level": self.level, "where": self.where, "message": self.message}


def has_errors(issues: list[Issue]) -> bool:
    return any(i.level == "error" for i in issues)


def safe_zone(platform: str) -> tuple[int, int, int, int]:
    left, right, bottom = _SAFE_ZONES[platform]
    return left, SAFE_TOP, right, bottom


def lint(spec: ReelSpec, root: Path, slug: str, *, probe: Probe | None = None) -> list[Issue]:
    probe = probe or cached_probe
    issues: list[Issue] = []

    def err(where: str, message: str) -> None:
        issues.append(Issue("error", where, message))

    def warn(where: str, message: str) -> None:
        issues.append(Issue("warning", where, message))

    def media(where: str, rel: str) -> MediaInfo | None:
        try:
            path = media_path(root, rel)
        except WorkspaceError as e:
            err(where, str(e))
            return None
        if not path.is_file():
            err(where, f"media/{rel} doesn't exist")
            return None
        try:
            return probe(str(path))
        except MediaError as e:
            err(where, str(e))
            return None

    if not spec.clips:
        err("clips", "the reel has no clips")
    for i, c in enumerate(spec.clips):
        w = f"clips[{i}]"
        info = media(f"{w}.file", c.file)
        if info is None:
            continue
        if not info.has_video:
            err(f"{w}.file", f"media/{c.file} has no picture")
            continue
        if info.still:
            if c.end - c.start > C.MAX_PHOTO_SECONDS:
                err(f"{w}.end", f"a photo shows for at most {C.MAX_PHOTO_SECONDS:g} s")
        else:
            if c.end > info.duration + 0.05:
                err(f"{w}.end", f"is past the end of media/{c.file} ({info.duration:.2f} s)")
            if c.motion != "none":
                warn(f"{w}.motion", "photo motion only moves photos; it is ignored on video")
        if 0 < c.volume < 1:
            warn(f"{w}.volume", "partial volume isn't supported yet: the clip plays at full volume")
    if spec.clips and spec.clips[-1].transition:
        warn(f"clips[{len(spec.clips) - 1}].transition", "the last clip has no next clip, so its transition is ignored")

    for i, o in enumerate(spec.overlays):
        w = f"overlays[{i}]"
        info = media(f"{w}.file", o.file)
        if info is None:
            continue
        if not info.has_video:
            err(f"{w}.file", f"media/{o.file} has no picture")
        elif not info.still and o.start + o.duration > info.duration + 0.05:
            err(f"{w}.duration", f"runs past the end of media/{o.file} ({info.duration:.2f} s)")

    if spec.music is not None:
        info = media("music.file", spec.music.file)
        if info is not None and not info.has_audio:
            err("music.file", f"media/{spec.music.file} has no sound")
        elif info is not None and spec.music.start >= info.duration:
            err("music.start", f"is past the end of the song ({info.duration:.2f} s)")

    if spec.captions.source == "words.json" and not (reel_dir(root, slug) / "words.json").is_file():
        err("captions.source", f"there is no words.json yet: run `reelcut transcribe {slug}`")

    total: float | None = None
    if not has_errors(issues):
        try:
            total = timeline.duration(to_project(spec, root, slug, probe=probe))
        except ProjectError as e:
            err(e.path, e.message)
        except (ConvertError, MediaError, WorkspaceError) as e:
            err("spec", str(e))
    if total is None:
        total = sum((c.end - c.start) / c.speed for c in spec.clips)
    limit = MAX_SECONDS[spec.platform]
    if total > limit:
        err("clips", f"the reel is {total:.1f} s; {spec.platform} allows {limit:g} s")
    elif spec.clips and total < MIN_SECONDS:
        warn("clips", f"the reel is only {total:.1f} s long")

    left, top, right, bottom = safe_zone(spec.platform)
    for i, t in enumerate(spec.texts):
        w = f"texts[{i}]"
        if t.at >= total:
            err(f"{w}.at", f"starts at {t.at:g} s, after the reel ends ({total:.2f} s)")
        elif t.at + t.duration > total + 0.05:
            warn(f"{w}.duration", f"runs past the end of the reel ({total:.2f} s)")
        cx, cy = t.x * C.WIDTH, t.y * C.HEIGHT
        if not top <= cy <= bottom:
            err(f"{w}.y", f"is outside the {spec.platform} safe zone")
        elif not left <= cx <= right:
            err(f"{w}.x", f"is outside the {spec.platform} safe zone")
        else:
            lines = t.text.split("\n")
            half_w = max(len(line) for line in lines) * t.size * CHAR_WIDTH / 2
            half_h = len(lines) * t.size * LINE_HEIGHT / 2
            if cx - half_w < left or cx + half_w > right or cy - half_h < top or cy + half_h > bottom:
                warn(w, f"may run outside the {spec.platform} safe zone: shorten it, make it smaller or move it")
    if spec.captions.source == "words.json" and spec.captions.y is not None:
        if not top <= spec.captions.y * C.HEIGHT <= bottom:
            err("captions.y", f"captions sit outside the {spec.platform} safe zone")

    text = caption_text(spec)
    cap_limit = CAPTION_LIMIT[spec.platform]
    if len(text) > cap_limit:
        err("post.caption", f"caption and hashtags are {len(text)} characters; {spec.platform} allows {cap_limit}")
    if spec.platform in HASHTAG_LIMIT:
        level, most = HASHTAG_LIMIT[spec.platform]
        if len(spec.post.hashtags) > most:
            issues.append(Issue(level, "post.hashtags",
                                f"{len(spec.post.hashtags)} hashtags; {spec.platform} wants at most {most}"))
    if not spec.post.caption.strip():
        warn("post.caption", "there is no caption yet")
    return issues
