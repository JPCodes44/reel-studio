"""Reel Studio settings: settings.json in the workspace, mode 600 (it holds the Postiz API key)."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from .spec import Platform
from .workspace import atomic_write

# whisper-cli has no model search of its own; these are checked in order when the setting is empty.
WHISPER_CANDIDATES: tuple[str, ...] = (
    "~/.local/share/reelcut/models/ggml-base.bin",  # multilingual: the old app's model (Hinglish reels)
    "~/.local/share/reelcut/models/ggml-small.en.bin",
    "~/.local/share/reelcut/models/ggml-base.en.bin",
    "~/.local/share/voxtype/models/ggml-base.en.bin",
    "~/.local/share/whisper.cpp/models/ggml-base.en.bin",
    "~/.cache/whisper/ggml-base.en.bin",
    "/usr/share/whisper.cpp/models/ggml-base.en.bin",
)
_SLOT = re.compile(r"([01]\d|2[0-3]):[0-5]\d")


class Channel(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str = Field(min_length=1)
    name: str = ""


class PostizSettings(BaseModel):
    model_config = ConfigDict(extra="forbid")

    base_url: str = "https://api.postiz.com/public/v1"
    api_key: str = ""
    channels: dict[Platform, Channel] = Field(default_factory=dict)
    # UPLOAD = lands in your TikTok inbox as a draft (add a trending sound, then publish).
    tiktok_method: Literal["UPLOAD", "DIRECT_POST"] = "UPLOAD"
    tiktok_privacy: Literal["PUBLIC_TO_EVERYONE", "MUTUAL_FOLLOW_FRIENDS", "FOLLOWER_OF_CREATOR", "SELF_ONLY"] = (
        "PUBLIC_TO_EVERYONE")
    youtube_privacy: Literal["public", "unlisted", "private"] = "public"

    @field_validator("base_url")
    @classmethod
    def _url(cls, v: str) -> str:
        v = v.strip().rstrip("/")
        if not v.startswith(("https://", "http://localhost", "http://127.0.0.1")):
            raise ValueError("the Postiz URL must be https (or localhost for self-hosted)")
        return v


class Settings(BaseModel):
    model_config = ConfigDict(extra="ignore")

    postiz: PostizSettings = Field(default_factory=PostizSettings)
    default_platforms: list[Platform] = Field(default_factory=lambda: ["instagram"])
    slots: list[str] = Field(default_factory=lambda: ["09:00", "12:30", "19:00"])
    whisper_model: str = ""  # empty = discover (WHISPER_CANDIDATES)
    whisper_language: str = "auto"

    @field_validator("slots")
    @classmethod
    def _slots(cls, v: list[str]) -> list[str]:
        v = sorted({s.strip() for s in v})
        if not v:
            raise ValueError("keep at least one posting time")
        for s in v:
            if not _SLOT.fullmatch(s):
                raise ValueError(f"posting time {s!r} must be HH:MM")
        return v

    @field_validator("whisper_language")
    @classmethod
    def _language(cls, v: str) -> str:
        v = v.strip().lower() or "auto"
        if not re.fullmatch(r"auto|[a-z]{2,3}", v):
            raise ValueError("language must be auto or a code like en, hi")
        return v


def settings_path(root: Path) -> Path:
    return root / "settings.json"


def load_settings(root: Path) -> Settings:
    path = settings_path(root)
    if not path.exists():
        return Settings()
    return Settings.model_validate_json(path.read_text(encoding="utf-8"))


def save_settings(root: Path, settings: Settings) -> None:
    settings = Settings.model_validate(settings.model_dump())
    atomic_write(settings_path(root), settings.model_dump_json(indent=2) + "\n", mode=0o600)


def discover_whisper_model() -> str | None:
    for candidate in WHISPER_CANDIDATES:
        path = Path(candidate).expanduser()
        if path.is_file():
            return str(path)
    return None


def whisper_model(settings: Settings) -> str | None:
    return settings.whisper_model.strip() or discover_whisper_model()
