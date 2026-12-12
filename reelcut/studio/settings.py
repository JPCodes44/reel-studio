"""Reel Studio settings: settings.json in the workspace, mode 600 (it holds the Postiz API key)."""

from __future__ import annotations

import re
import sys
import urllib.parse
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
_LOCAL_HOSTS = {"localhost", "127.0.0.1", "::1"}
_SLOT = re.compile(r"([01]\d|2[0-3]):[0-5]\d")


class Channel(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str = Field(min_length=1)
    name: str = ""


class PostizSettings(BaseModel):
    model_config = ConfigDict(extra="ignore")  # a newer version's extra field must not break an older one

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
        try:
            parts = urllib.parse.urlsplit(v)
            host, _ = parts.hostname, parts.port  # .port raises on a bad port
        except ValueError:
            raise ValueError("that isn't a valid Postiz URL") from None
        if parts.username is not None or parts.password is not None or "@" in parts.netloc:
            raise ValueError("the Postiz URL must not contain a user name or password")
        if not host or parts.scheme not in ("http", "https"):
            raise ValueError("the Postiz URL must start with https:// (or http://localhost for self-hosted)")
        if parts.scheme == "http" and host not in _LOCAL_HOSTS:
            raise ValueError("the Postiz URL must be https (http is only for localhost, self-hosted)")
        return v


def _https(v: str, what: str) -> str:
    v = v.strip().rstrip("/")
    if not v:
        return v
    try:
        parts = urllib.parse.urlsplit(v)
        host, _ = parts.hostname, parts.port
    except ValueError:
        raise ValueError(f"that isn't a valid {what} address") from None
    if parts.scheme != "https" or not host or parts.username is not None or parts.password is not None:
        raise ValueError(f"the {what} address must start with https:// and hold no user name or password")
    return v


class InstagramAccount(BaseModel):
    """The account direct posts go out as. The token posts as you: settings.json is mode 600."""
    model_config = ConfigDict(extra="ignore")

    token: str = ""
    user_id: str = ""
    username: str = ""
    issued: str = ""  # when the token was made or last renewed (UTC, ISO)


class DirectSettings(BaseModel):
    """Posting without a service in between, the old Reelcut's way (direct.py)."""
    model_config = ConfigDict(extra="ignore")

    instagram: InstagramAccount = Field(default_factory=InstagramAccount)
    scheduler_url: str = ""  # Reelcut's scheduler backend, https://<deployment>.convex.cloud
    scheduler_key: str = ""

    @field_validator("scheduler_url")
    @classmethod
    def _url(cls, v: str) -> str:
        return _https(v, "scheduler")


class Settings(BaseModel):
    model_config = ConfigDict(extra="ignore")

    postiz: PostizSettings = Field(default_factory=PostizSettings)
    direct: DirectSettings = Field(default_factory=DirectSettings)
    default_platforms: list[Platform] = Field(default_factory=lambda: ["instagram"])
    slots: list[str] = Field(default_factory=lambda: ["09:00", "12:30", "19:00"])
    whisper_model: str = ""  # empty = discover (WHISPER_CANDIDATES)
    whisper_language: str = "auto"
    modal_limit: float = Field(default=30.0, gt=0)  # dollars a month the header's Modal meter fills against (Modal's free credit)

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
    try:
        return Settings.model_validate_json(path.read_text(encoding="utf-8"))
    except (ValueError, OSError) as e:  # pydantic's ValidationError is a ValueError; so is bad JSON / bad UTF-8
        _keep_bad_copy(path, e)
        return Settings()


def _keep_bad_copy(path: Path, error: Exception) -> None:
    """An unreadable settings.json must not take pages down: fall back to defaults, keep a .bad copy."""
    bad = path.with_name(path.name + ".bad")
    detail = str(error).strip().splitlines()
    print(f"reelcut: settings.json is invalid, using defaults ({detail[0] if detail else error!r}"
          f"{'; ' + detail[1] if len(detail) > 1 else ''}). A copy is kept in {bad.name}", file=sys.stderr)
    try:
        atomic_write(bad, path.read_text(encoding="utf-8", errors="replace"), mode=0o600)
    except OSError:
        pass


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
