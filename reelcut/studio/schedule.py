"""schedule.json: planned posts. One entry is one reel at one time, on one or more platforms.

Statuses: planned (not sent anywhere), queued (Postiz has it for later), posted, failed (the last
send went wrong; `error` says why, and it can be sent again). Times are local, minute precision.
"""

from __future__ import annotations

import datetime as dt
import json
import secrets
from collections.abc import Callable
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from . import postiz
from .settings import load_settings
from .spec import Platform, caption_text, load_spec
from .workspace import atomic_write, check_slug, reel_dir

Status = Literal["planned", "queued", "posted", "failed"]
Clock = Callable[[], dt.datetime]
EDITABLE = ("when", "platforms", "note", "channel", "status")
SEARCH_DAYS = 15


def new_id() -> str:
    return "s_" + secrets.token_hex(4)


def minutes(when: dt.datetime) -> str:
    return when.replace(second=0, microsecond=0).isoformat(timespec="minutes")


class PostizPost(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str
    integration: str = ""
    platform: str = ""


class ScheduleEntry(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str = Field(default_factory=new_id)
    slug: str
    platforms: list[Platform] = Field(min_length=1)
    when: str
    status: Status = "planned"
    channel: Literal["postiz", "manual"] = "postiz"
    note: str = ""
    error: str = ""
    postiz: list[PostizPost] = Field(default_factory=list)
    events: list[dict[str, str]] = Field(default_factory=list)

    @field_validator("slug")
    @classmethod
    def _slug(cls, v: str) -> str:
        return check_slug(v)

    @field_validator("platforms")
    @classmethod
    def _platforms(cls, v: list[str]) -> list[str]:
        return list(dict.fromkeys(v))

    @field_validator("when")
    @classmethod
    def _when(cls, v: str) -> str:
        try:
            when = dt.datetime.fromisoformat(v.strip())
        except ValueError:
            raise ValueError(f"{v!r} is not a date and time like 2026-12-08T19:00") from None
        if when.tzinfo is not None:
            when = when.astimezone().replace(tzinfo=None)
        return minutes(when)


def schedule_path(root: Path) -> Path:
    return root / "schedule.json"


def load_schedule(root: Path) -> list[ScheduleEntry]:
    path = schedule_path(root)
    if not path.exists():
        return []
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return [ScheduleEntry.model_validate(e) for e in data["entries"]]
    except (ValueError, KeyError, TypeError) as e:
        raise ValueError(f"schedule.json is broken ({e}); fix or delete it") from None


def save_schedule(root: Path, entries: list[ScheduleEntry]) -> None:
    ordered = sorted(entries, key=lambda e: (e.when, e.id))
    data = {"version": 1, "entries": [e.model_dump(mode="json") for e in ordered]}
    atomic_write(schedule_path(root), json.dumps(data, indent=2, ensure_ascii=False) + "\n")


def find(entries: list[ScheduleEntry], entry_id: str) -> ScheduleEntry:
    for e in entries:
        if e.id == entry_id:
            return e
    raise ValueError(f"there is no scheduled post {entry_id!r}")


def replace(entries: list[ScheduleEntry], entry: ScheduleEntry) -> list[ScheduleEntry]:
    return [entry if e.id == entry.id else e for e in entries]


def add_event(entry: ScheduleEntry, text: str, now: dt.datetime | None = None) -> None:
    entry.events.append({"at": minutes(now or dt.datetime.now()), "text": text})


def next_free_slot(entries: list[ScheduleEntry], slots: list[str], now: dt.datetime) -> str:
    """The first posting time (from `slots`, HH:MM) after `now` that no entry uses yet."""
    taken = {e.when for e in entries}
    for day in range(SEARCH_DAYS):
        date = (now + dt.timedelta(days=day)).date()
        for slot in sorted(slots):
            hour, minute = (int(x) for x in slot.split(":"))
            at = dt.datetime.combine(date, dt.time(hour, minute))
            if at > now and minutes(at) not in taken:
                return minutes(at)
    return minutes(now + dt.timedelta(days=SEARCH_DAYS))


def _reel_spec_path(root: Path, slug: str) -> Path:
    path = reel_dir(root, check_slug(slug)) / "spec.json"
    if not path.is_file():
        raise ValueError(f"there is no reel named {slug}")
    return path


def add(root: Path, slug: str, platforms: list[str], when: str | None = None, *, channel: str = "postiz",
        note: str = "", clock: Clock | None = None) -> ScheduleEntry:
    spec_path = _reel_spec_path(root, slug)
    now = (clock or dt.datetime.now)()
    entries = load_schedule(root)
    entry = ScheduleEntry(slug=slug, platforms=list(platforms) or [load_spec(spec_path).platform],
                          when=when or next_free_slot(entries, load_settings(root).slots, now),
                          channel=channel, note=note)
    add_event(entry, "Planned", now)
    save_schedule(root, [*entries, entry])
    return entry


def _in_postiz(entry: ScheduleEntry) -> bool:
    return entry.status == "queued" and bool(entry.postiz)


def apply_update(entry: ScheduleEntry, changes: dict[str, Any], *, clock: Clock | None = None) -> ScheduleEntry:
    unknown = set(changes) - set(EDITABLE)
    if unknown:
        raise ValueError(f"can't change {', '.join(sorted(unknown))} here")
    status = changes.get("status")
    if status not in (None, "planned", "posted"):
        raise ValueError("a post can only be marked planned or posted by hand")
    moving = {"when", "platforms", "channel"} & set(changes)
    if _in_postiz(entry) and (moving or status == "planned"):
        raise ValueError("This post is queued in Postiz: cancel it there first, then change it")
    now = (clock or dt.datetime.now)()
    data = entry.model_dump()
    data.update({k: v for k, v in changes.items() if k != "status"})
    new = ScheduleEntry.model_validate(data)
    if status == "posted" and entry.status != "posted":
        new.status, new.error = "posted", ""
        if dt.datetime.fromisoformat(new.when) > now:
            new.when = minutes(now)
        add_event(new, "Marked as posted", now)
    elif status == "planned" and entry.status != "planned":
        new.status, new.error = "planned", ""
        add_event(new, "Back to planned", now)
    elif moving or "note" in changes:
        add_event(new, "Changed", now)
    return new


def send_to_postiz(root: Path, entry: ScheduleEntry, *, now: bool = False, client: postiz.Client | None = None,
                   clock: Clock | None = None) -> ScheduleEntry:
    """Uploads the render and schedules it (or posts it now) through Postiz.

    Returns an updated copy for the caller to save. Postiz problems don't raise: the copy has
    status "failed" and the reason in `error`. Refusals that need no network (already sent, no
    such reel) raise ValueError.
    """
    if _in_postiz(entry):
        raise ValueError("This post is already queued in Postiz")
    if entry.status == "posted":
        raise ValueError("This post is already posted")
    spec_path = _reel_spec_path(root, entry.slug)
    video = spec_path.parent / "out/reel.mp4"
    spec = load_spec(spec_path)
    current = (clock or dt.datetime.now)().replace(second=0, microsecond=0)
    out = entry.model_copy(deep=True)
    try:
        if video.is_file() and video.stat().st_mtime < spec_path.stat().st_mtime:
            raise postiz.PostizError("The reel changed after its last render: render again before sending")
        client = client or postiz.Client(load_settings(root).postiz)
        posts = postiz.schedule_reel(client, video, list(entry.platforms), caption_text(spec), spec.title, entry.when,
                                     first_comment=spec.post.first_comment, now=now, clock=lambda: current)
    except postiz.PostizError as e:
        out.status, out.error = "failed", str(e)
        add_event(out, f"Postiz: {e}", current)
        return out
    out.postiz = [PostizPost(**p) for p in posts]
    out.channel, out.error = "postiz", ""
    if now:
        out.status, out.when = "posted", minutes(current)
        add_event(out, "Posted now through Postiz", current)
    else:
        out.status = "queued"
        add_event(out, f"Queued in Postiz for {', '.join(entry.platforms)}", current)
    return out


def cancel_in_postiz(root: Path, entry: ScheduleEntry, *, client: postiz.Client | None = None,
                     clock: Clock | None = None) -> ScheduleEntry:
    """Deletes the entry's queued Postiz posts; returns a planned copy. Raises PostizError."""
    if not entry.postiz:
        return entry
    if entry.status == "posted":
        raise ValueError("Already posted: delete it on the platform itself")
    client = client or postiz.Client(load_settings(root).postiz)
    for post in entry.postiz:
        client.delete(post.id)
    out = entry.model_copy(deep=True)
    out.postiz, out.status = [], "planned"
    add_event(out, "Cancelled in Postiz", (clock or dt.datetime.now)())
    return out
