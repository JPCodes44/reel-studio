"""Turns a ReelSpec into the engine's Project, ready for export.export / export.render_frame.

Ids come from positions (trk_main, trk_ov0, clip_0, ovl_0, txt_0), so converting the same spec twice
gives the same project. Media paths come out absolute. The engine's own validation runs last, so
anything it would refuse is reported here with its field path.
"""

from __future__ import annotations

import json
from collections.abc import Callable
from pathlib import Path

from ..core import constants as C
from ..core.importer import _caption_home
from ..core.model import Captions, Clip, Look, Music, Placement, Post, Project, Text, Track, Word
from ..media import MediaInfo
from .probecache import cached_probe
from .spec import ReelSpec
from .workspace import media_path, reel_dir

Probe = Callable[[str], MediaInfo]
_GAP = 1e-6  # the engine's own overlap tolerance


class ConvertError(ValueError):
    pass


def load_words(folder: Path) -> list[Word]:
    path = folder / "words.json"
    if not path.is_file():
        return []
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as e:
        raise ConvertError(f"{path} is not readable JSON ({e})") from None
    words = data.get("words") if isinstance(data, dict) else None
    if not isinstance(words, list):
        raise ConvertError(f"{path} has no word list")
    out = []
    for w in words:
        try:
            out.append(Word(str(w["text"]), float(w["start"]), float(w["end"])))
        except (KeyError, TypeError, ValueError):
            raise ConvertError(f"{path} has a malformed word: {w!r}") from None
    return out


def _source(root: Path, rel: str, probe: Probe) -> MediaInfo:
    info = probe(str(media_path(root, rel)))
    if not info.has_video:
        raise ConvertError(f"media/{rel} has no picture")
    return info


def _clip(info: MediaInfo, start: float, end: float, audio: bool, clip_id: str) -> Clip:
    if info.still:
        return Clip(info.path, in_=start, out=end, still=True, audio=False, source_duration=C.MAX_PHOTO_SECONDS,
                    width=info.width, height=info.height, id=clip_id)
    return Clip(info.path, in_=start, out=end, source_duration=info.duration, audio=audio and info.has_audio,
                width=info.width, height=info.height, id=clip_id)


def to_project(spec: ReelSpec, root: Path, slug: str, *, probe: Probe | None = None) -> Project:
    probe = probe or cached_probe
    folder = reel_dir(root, slug)
    project = Project(fps=spec.fps)
    project.tracks[0].id = "trk_main"
    for i, c in enumerate(spec.clips):
        clip = _clip(_source(root, c.file, probe), c.start, c.end, c.volume > 0, f"clip_{i}")
        clip.speed, clip.zoom, clip.pan_x, clip.pan_y = c.speed, c.zoom, c.pan_x, c.pan_y
        clip.motion, clip.transition, clip.transition_seconds = c.motion, c.transition, c.transition_seconds
        project.clips.append(clip)

    overlay_tracks: list[Track] = []
    for i, o in enumerate(spec.overlays):
        info = _source(root, o.file, probe)
        start = 0.0 if info.still else o.start
        clip = _clip(info, start, start + o.duration, False, f"ovl_{i}")
        clip.place = Placement(start=o.at, scale=o.scale, x=o.x, y=o.y)
        end = o.at + o.duration
        home = next((t for t in overlay_tracks
                     if all(end <= x.place.start + _GAP or o.at >= x.place.start + x.duration - _GAP for x in t.items)),
                    None)
        if home is None:
            home = Track(kind="overlay", id=f"trk_ov{len(overlay_tracks)}")
            overlay_tracks.append(home)
        home.items.append(clip)
    project.tracks.extend(overlay_tracks)

    project.texts = [
        Text(text=t.text, start=t.at, end=t.at + t.duration, x=t.x, y=t.y, size=t.size, animation=t.entrance,
             style=t.style, fill=t.color.upper() if t.color else None, id=f"txt_{i}")
        for i, t in enumerate(spec.texts)
    ]
    x_home, y_home = _caption_home(spec.platform)
    words = load_words(folder) if spec.captions.source == "words.json" else []
    project.captions = Captions(words=words, style=spec.captions.style, x=x_home,
                                y=y_home if spec.captions.y is None else spec.captions.y,
                                auto=spec.captions.y is None)
    if spec.music is not None:
        project.music = Music(path=str(media_path(root, spec.music.file)), volume=spec.music.volume,
                              offset=spec.music.start, duck=spec.music.duck)
    project.look = Look(filter=spec.look)
    project.post = Post(caption=spec.post.caption, hashtags=" ".join(spec.post.hashtags), platform=spec.platform)
    project.validate()
    return project
