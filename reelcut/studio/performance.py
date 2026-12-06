"""performance/log.jsonl: the numbers each posted reel got. They feed Results and the context pack.

Logging the same reel and platform again records newer numbers; analytics read the last line per
(slug, platform). `posted_at` comes from the schedule, so best posting times can be learned.
"""

from __future__ import annotations

import datetime as dt
from collections import defaultdict
from collections.abc import Callable
from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator

from .schedule import load_schedule
from .settings import load_settings
from .spec import Platform, ReelSpec, load_spec
from .workspace import check_slug, reel_dir

HOOK_SECONDS = 3.0  # a text that starts this early counts as the hook
MIN_TIMED_POSTS = 3


class LogEntry(BaseModel):
    model_config = ConfigDict(extra="ignore")

    slug: str
    platform: Platform
    views: int = Field(ge=0)
    likes: int = Field(0, ge=0)
    comments: int = Field(0, ge=0)
    shares: int = Field(0, ge=0)
    date: str
    posted_at: str | None = None
    hook: str = ""
    title: str = ""

    @field_validator("date")
    @classmethod
    def _date(cls, v: str) -> str:
        return dt.date.fromisoformat(v).isoformat()

    @field_validator("posted_at")
    @classmethod
    def _posted_at(cls, v: str | None) -> str | None:
        if v is not None:
            dt.datetime.fromisoformat(v)  # a bad value skips the line instead of breaking best_slots
        return v


def log_path(root: Path) -> Path:
    return root / "performance" / "log.jsonl"


def append(root: Path, entry: LogEntry) -> None:
    path = log_path(root)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as f:
        f.write(entry.model_dump_json() + "\n")


def load_log(root: Path) -> list[LogEntry]:
    path = log_path(root)
    if not path.is_file():
        return []
    out = []
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        if not line.strip():
            continue
        try:
            out.append(LogEntry.model_validate_json(line))
        except ValidationError:  # bad JSON or missing fields: skip the line, keep the rest
            continue
    return out


def latest(entries: list[LogEntry]) -> list[LogEntry]:
    last: dict[tuple[str, str], LogEntry] = {}
    for e in entries:
        last[(e.slug, e.platform)] = e
    return list(last.values())


def hook_of(spec: ReelSpec) -> str:
    early = [t for t in sorted(spec.texts, key=lambda t: t.at) if t.at <= HOOK_SECONDS]
    if early:
        return " ".join(early[0].text.split())
    return spec.post.caption.strip().split("\n")[0].strip()


def posted_at(root: Path, slug: str, platform: str, now: dt.datetime) -> str | None:
    """When the schedule says this reel went out on this platform (the latest such time up to now)."""
    times = [e.when for e in load_schedule(root)
             if e.slug == slug and platform in e.platforms and e.status in ("queued", "posted")
             and dt.datetime.fromisoformat(e.when) <= now]
    return max(times) if times else None


def make_entry(root: Path, slug: str, views: int, *, platform: str | None = None, likes: int = 0, comments: int = 0,
               shares: int = 0, date: str | None = None, clock: Callable[[], dt.datetime] | None = None) -> LogEntry:
    spec_path = reel_dir(root, check_slug(slug)) / "spec.json"
    if not spec_path.is_file():
        raise ValueError(f"there is no reel named {slug}")
    spec = load_spec(spec_path)
    now = (clock or dt.datetime.now)()
    chosen = platform or spec.platform
    return LogEntry(slug=slug, platform=chosen, views=views, likes=likes, comments=comments, shares=shares,
                    date=date or now.date().isoformat(), posted_at=posted_at(root, slug, chosen, now),
                    hook=hook_of(spec), title=spec.title)


def best_slots(entries: list[LogEntry], n: int = 3) -> list[str]:
    """Posting hours ranked by average views ("19:00", ...); empty until 3 posts have a posting time."""
    timed = [e for e in entries if e.posted_at]
    if len(timed) < MIN_TIMED_POSTS:
        return []
    by_hour: dict[int, list[int]] = defaultdict(list)
    for e in timed:
        by_hour[dt.datetime.fromisoformat(e.posted_at).hour].append(e.views)
    ranked = sorted(by_hour.items(), key=lambda kv: (-sum(kv[1]) / len(kv[1]), kv[0]))
    return [f"{hour:02d}:00" for hour, _ in ranked[:n]]


def suggest_slots(root: Path) -> tuple[list[str], str]:
    best = best_slots(latest(load_log(root)))
    return (best, "performance") if best else (load_settings(root).slots, "settings")
