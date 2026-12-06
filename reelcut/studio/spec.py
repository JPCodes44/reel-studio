"""The reel spec: the JSON file Claude or Codex writes for each reel (reels/<slug>/spec.json).

Deliberately simpler than the engine's project file: times are seconds, media paths are relative
to media/, and every choice is a name from a fixed list. Validation here is per field; the
cross-file checks (files exist, times fit, safe zones) are in lint.py.
"""

from __future__ import annotations

import json
import re
import shutil
import time
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from ..core import constants as C
from .workspace import atomic_write, reel_dir

Platform = Literal["instagram", "facebook", "youtube", "tiktok"]
PLATFORMS: tuple[str, ...] = C.PLATFORMS
Transition = Literal[tuple(C.TRANSITIONS)]  # type: ignore[valid-type]
Motion = Literal[C.MOTIONS]  # type: ignore[valid-type]
TextStyle = Literal[C.TEXT_STYLES]  # type: ignore[valid-type]
Entrance = Literal[C.ANIMATIONS]  # type: ignore[valid-type]
CaptionStyle = Literal[C.CAPTION_STYLES]  # type: ignore[valid-type]
LookName = Literal[tuple(C.FILTERS)]  # type: ignore[valid-type]
COLOR = r"^#[0-9a-fA-F]{6}([0-9a-fA-F]{2})?$"
MIN_SECONDS = C.MIN_CLIP_SECONDS


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class SpecClip(Strict):
    file: str = Field(min_length=1, description="Path relative to media/")
    start: float = Field(0.0, ge=0, description="Source seconds where the clip starts")
    end: float = Field(gt=0, description="Source seconds where the clip ends")
    speed: float = Field(1.0, ge=0.25, le=4.0)
    zoom: float = Field(1.0, ge=1.0, le=3.0)
    pan_x: float = Field(0.0, ge=-1.0, le=1.0)
    pan_y: float = Field(0.0, ge=-1.0, le=1.0)
    motion: Motion = Field("none", description="Photo motion (Ken Burns); photos only")
    transition: Transition | None = Field(None, description="Transition into the next clip")
    transition_seconds: float = Field(C.TRANSITION_DEFAULT_SECONDS, ge=C.TRANSITION_MIN_SECONDS,
                                      le=C.TRANSITION_MAX_SECONDS)
    volume: float = Field(1.0, ge=0.0, le=1.0, description="0 mutes the clip; above 0 plays at full volume")

    @model_validator(mode="after")
    def _times(self) -> SpecClip:
        if self.end - self.start < MIN_SECONDS - 1e-9:
            raise ValueError(f"end must be at least {MIN_SECONDS:.3f} s after start")
        return self


class SpecOverlay(Strict):
    file: str = Field(min_length=1, description="Path relative to media/ (video or image)")
    at: float = Field(ge=0, description="Reel seconds when it appears")
    duration: float = Field(ge=MIN_SECONDS)
    start: float = Field(0.0, ge=0, description="Source seconds to start from (videos)")
    x: float = Field(0.5, ge=0, le=1)
    y: float = Field(0.5, ge=0, le=1)
    scale: float = Field(0.4, ge=0.1, le=1.0)


class SpecText(Strict):
    text: str = Field(min_length=1)
    at: float = Field(0.0, ge=0)
    duration: float = Field(3.0, ge=MIN_SECONDS)
    x: float = Field(0.5, ge=0, le=1)
    y: float = Field(0.2, ge=0, le=1)
    size: int = Field(96, ge=40, le=200)
    style: TextStyle = "plain"
    color: str | None = Field(None, pattern=COLOR)
    entrance: Entrance = "pop"


class SpecCaptions(Strict):
    source: Literal["words.json", "none"] = "none"
    style: CaptionStyle = "highlight"
    y: float | None = Field(None, ge=0, le=1, description="null = the platform's caption home")


class SpecMusic(Strict):
    file: str = Field(min_length=1)
    start: float = Field(0.0, ge=0, description="Song seconds to start from")
    volume: float = Field(0.35, ge=0, le=2)
    duck: bool = True


class SpecPost(Strict):
    caption: str = ""
    hashtags: list[str] = Field(default_factory=list)
    first_comment: str | None = None

    @field_validator("hashtags")
    @classmethod
    def _tags(cls, tags: list[str]) -> list[str]:
        out = []
        for tag in tags:
            tag = tag.strip()
            if not tag:
                continue
            tag = tag if tag.startswith("#") else "#" + tag
            if not re.fullmatch(r"#[^\s#]+", tag):
                raise ValueError(f"hashtag {tag!r} must be one word")
            out.append(tag)
        return out


class ReelSpec(Strict):
    version: Literal[1] = 1
    title: str = Field(min_length=1, max_length=100)
    platform: Platform = "instagram"
    fps: Literal[30, 60] = 30
    clips: list[SpecClip] = Field(default_factory=list)
    overlays: list[SpecOverlay] = Field(default_factory=list)
    texts: list[SpecText] = Field(default_factory=list)
    captions: SpecCaptions = Field(default_factory=SpecCaptions)
    music: SpecMusic | None = None
    look: LookName | None = None
    post: SpecPost = Field(default_factory=SpecPost)


def load_spec(path: Path) -> ReelSpec:
    return ReelSpec.model_validate_json(Path(path).read_text(encoding="utf-8"))


def dump_spec(spec: ReelSpec) -> str:
    return json.dumps(spec.model_dump(mode="json"), indent=2, ensure_ascii=False) + "\n"


def save_spec(folder: Path, spec: ReelSpec, *, revision: bool = True) -> None:
    """Writes spec.json atomically; the previous version is copied to revisions/ first."""
    spec = ReelSpec.model_validate(spec.model_dump())  # re-validate before touching disk
    path = folder / "spec.json"
    if revision and path.exists():
        rev = folder / "revisions"
        rev.mkdir(parents=True, exist_ok=True)
        shutil.copy2(path, rev / f"{time.strftime('%Y%m%d-%H%M%S')}-{time.time_ns() % 1_000_000_000:09d}.json")
    atomic_write(path, dump_spec(spec))


def revisions(folder: Path) -> list[Path]:
    rev = folder / "revisions"
    return sorted(rev.glob("*.json")) if rev.is_dir() else []


def skeleton(slug: str, platform: str = "instagram") -> ReelSpec:
    return ReelSpec(title=slug.replace("-", " ").capitalize(), platform=platform)


def new_reel(root: Path, slug: str, platform: str = "instagram", force: bool = False) -> Path:
    folder = reel_dir(root, slug)
    if (folder / "spec.json").exists() and not force:
        raise FileExistsError(f"reel {slug} already exists (use --force to replace it)")
    folder.mkdir(parents=True, exist_ok=True)
    save_spec(folder, skeleton(slug, platform))
    return folder / "spec.json"


def caption_text(spec: ReelSpec) -> str:
    tags = " ".join(spec.post.hashtags)
    return spec.post.caption.strip() + (("\n\n" + tags) if tags else "")
