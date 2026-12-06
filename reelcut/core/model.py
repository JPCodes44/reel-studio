"""The project: plain dataclasses, JSON in and out, and validation.

Every value has a documented range. A value outside it raises ValidationError
naming the field (for example "tracks[0].items[2].speed"); nothing is clamped.
"""

from __future__ import annotations

import math
import os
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


# Edits address these by name, so no item may take them as its id.
RESERVED_IDS = frozenset({"project", "captions", "music", "look", "post", "tracks", "texts", "effects"})
ID_PATTERN = re.compile(r"[A-Za-z0-9_-]+")


def check_range(path: str, value, lo: float, hi: float) -> None:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        raise ValidationError(path, f"must be a number, got {value!r}")
    if value < lo or value > hi:
        raise ValidationError(path, f"must be between {lo:g} and {hi:g}, got {value:g}")


def check_choice(path: str, value, choices) -> None:
    if value not in choices:
        raise ValidationError(path, f"must be one of {', '.join(map(str, choices))}, got {value!r}")


def check_absolute(path: str, value: str) -> None:
    """Media paths are absolute in memory (the .reel file stores them relative; load turns them back)."""
    if not os.path.isabs(value):
        raise ValidationError(path, f"must be an absolute path, got {value!r}")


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
        check_absolute(f"{path}.path", self.path)
        for name in ("audio", "still"):
            if not isinstance(getattr(self, name), bool):
                raise ValidationError(f"{path}.{name}", "must be true or false")
        for name in ("width", "height"):
            value = getattr(self, name)
            if isinstance(value, bool) or not isinstance(value, int):
                raise ValidationError(f"{path}.{name}", "must be a whole number")
            check_range(f"{path}.{name}", value, 0, 100000)
        check_range(f"{path}.source_duration", self.source_duration, 0.0, C.MAX_START_SECONDS)
        check_range(f"{path}.in", self.in_, 0.0, C.MAX_START_SECONDS)
        check_range(f"{path}.out", self.out, 0.0, C.MAX_START_SECONDS)
        if self.out - self.in_ < C.MIN_CLIP_SECONDS - 1e-9:
            raise ValidationError(f"{path}.out", f"must be at least {C.MIN_CLIP_SECONDS:.3f} s after in")
        check_range(f"{path}.speed", self.speed, 0.25, 4.0)
        check_range(f"{path}.zoom", self.zoom, 1.0, 3.0)
        check_range(f"{path}.pan_x", self.pan_x, -1.0, 1.0)
        check_range(f"{path}.pan_y", self.pan_y, -1.0, 1.0)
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
        if not isinstance(self.text, str):
            raise ValidationError(f"{path}.text", "must be text")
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
        if self.path is not None and not isinstance(self.path, str):
            raise ValidationError(f"{path}.path", "must be text or nothing")
        if self.path is not None:
            check_absolute(f"{path}.path", self.path)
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
        if self.lut is not None and not isinstance(self.lut, str):
            raise ValidationError(f"{path}.lut", "must be text or nothing")
        if self.lut is not None:
            check_absolute(f"{path}.lut", self.lut)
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
            if not isinstance(item_id, str) or not item_id:
                raise ValidationError(path, "id must be non-empty text")
            if not ID_PATTERN.fullmatch(item_id):
                raise ValidationError(path, f"id {item_id!r} may only hold letters, digits, _ and -")
            if item_id in RESERVED_IDS:
                raise ValidationError(path, f"id {item_id!r} is reserved (it names a part of the project)")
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
            # Only the JSON name ("in") is accepted, never the attribute name ("in_").
            if key in _RENAMES or _UNRENAMES.get(key, key) not in names:
                raise ValidationError(f"{path}.{key}", "unknown field")
            name = _UNRENAMES.get(key, key)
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
