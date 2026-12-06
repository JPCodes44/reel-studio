"""The edits people make, built from the primitives in edits.py.

Each function looks at the project and returns a Command; History.apply runs it.
"""

from __future__ import annotations

from . import constants as C
from . import timeline
from .edits import Batch, Command, EditError, Insert, Move, Remove, SetProps, locate
from .ids import new_id
from .model import Clip, Effect, Grade, Placement, Project, Text, Track, to_dict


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
                 "body": None, "motion": "none", "grade": to_dict(Grade())})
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
