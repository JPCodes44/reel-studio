"""schedule.json: planned posts. One entry is one reel at one time, on one or more platforms.

Statuses: planned (not sent anywhere), queued (Postiz or Reelcut's scheduler has it for later), posted, failed (the last
send went wrong; `error` says why, and it can be sent again). Times are local, minute precision.
"""

from __future__ import annotations

import contextlib
import datetime as dt
import fcntl
import json
import secrets
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from . import direct, postiz
from .settings import load_settings, save_settings
from .spec import Platform, caption_text, load_spec
from .workspace import atomic_write, check_slug, reel_dir

Status = Literal["planned", "queued", "posted", "failed"]
Clock = Callable[[], dt.datetime]
EDITABLE = ("when", "platforms", "note", "channel", "status")
SEARCH_DAYS = 15
LOCK_TIMEOUT_S = 10.0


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
    channel: Literal["postiz", "manual", "direct"] = "postiz"
    note: str = ""
    error: str = ""
    postiz: list[PostizPost] = Field(default_factory=list)
    direct_id: str = ""  # the post's id in Reelcut's scheduler while it waits there (channel "direct")
    link: str = ""  # where the post is, once a direct post is out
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


@contextlib.contextmanager
def _locked(root: Path, timeout: float = LOCK_TIMEOUT_S):
    path = root / "schedule.lock"
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a") as f:
        deadline = time.monotonic() + timeout
        while True:
            try:
                fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except OSError:
                if time.monotonic() >= deadline:
                    raise ValueError("schedule.json is busy (another reelcut is writing it); try again") from None
                time.sleep(0.05)
        try:
            yield
        finally:
            fcntl.flock(f, fcntl.LOCK_UN)


def update_schedule(root: Path, fn: Callable[[list[ScheduleEntry]], list[ScheduleEntry]]) -> list[ScheduleEntry]:
    """Load, apply `fn` (entries -> new entries) and save, all under an inter-process lock.

    Never call it around a network request: do the request first, then record the result here.
    """
    with _locked(root):
        entries = fn(load_schedule(root))
        save_schedule(root, entries)
        return entries


def upsert(root: Path, entry: ScheduleEntry) -> None:
    """Saves `entry` over the stored one with its id; a vanished entry is added back, never dropped."""
    def fn(entries: list[ScheduleEntry]) -> list[ScheduleEntry]:
        if any(e.id == entry.id for e in entries):
            return replace(entries, entry)
        return [*entries, entry]
    update_schedule(root, fn)


def remove_entry(root: Path, entry_id: str) -> None:
    update_schedule(root, lambda entries: [e for e in entries if e.id != entry_id])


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
    platforms = list(platforms) or [load_spec(spec_path).platform]
    slots = load_settings(root).slots
    made: list[ScheduleEntry] = []

    def fn(entries: list[ScheduleEntry]) -> list[ScheduleEntry]:
        entry = ScheduleEntry(slug=slug, platforms=platforms, when=when or next_free_slot(entries, slots, now),
                              channel=channel, note=note)
        add_event(entry, "Planned", now)
        made.append(entry)
        return [*entries, entry]

    update_schedule(root, fn)
    return made[0]


def _in_postiz(entry: ScheduleEntry) -> bool:
    return entry.status == "queued" and bool(entry.postiz)


def _in_scheduler(entry: ScheduleEntry) -> bool:
    return entry.status == "queued" and bool(entry.direct_id)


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
    if _in_scheduler(entry) and (moving or status == "planned"):
        raise ValueError("This post is queued to go out by itself: remove it, then plan it again to change it")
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
    # Postiz has accepted the post by now: nothing below may raise, or the ids are lost.
    out.postiz = [PostizPost(id=str(p.get("id", "")), integration=str(p.get("integration", "")),
                             platform=str(p.get("platform", ""))) for p in posts]
    out.channel, out.error = "postiz", ""
    if now:
        out.status, out.when = "posted", minutes(current)
        add_event(out, "Posted now through Postiz", current)
    else:
        out.status = "queued"
        add_event(out, f"Queued in Postiz for {', '.join(entry.platforms)}", current)
    return out


def send_direct(root: Path, entry: ScheduleEntry, *, now: bool = False, instagram: direct.Instagram | None = None,
                scheduler: direct.Scheduler | None = None, clock: Clock | None = None,
                progress: Callable[[str], None] | None = None) -> ScheduleEntry:
    """Posts the render straight to Instagram now, or hands it to Reelcut's scheduler for `entry.when`.

    Like send_to_postiz: returns an updated copy to save; Instagram and scheduler problems don't
    raise, the copy is "failed" with the reason in `error`.
    """
    if _in_postiz(entry) or _in_scheduler(entry):
        raise ValueError("This post is already queued")
    if entry.status == "posted":
        raise ValueError("This post is already posted")
    spec_path = _reel_spec_path(root, entry.slug)
    video = spec_path.parent / "out/reel.mp4"
    spec = load_spec(spec_path)
    current = (clock or dt.datetime.now)().replace(second=0, microsecond=0)
    out = entry.model_copy(deep=True)
    try:
        other = [p for p in entry.platforms if p not in direct.PLATFORMS]
        if other:
            raise direct.DirectError(f"Direct posting is Instagram only: take {', '.join(other)} off this post, "
                                     "or send it another way")
        if not video.is_file():
            raise direct.DirectError("Render the reel first")
        if video.stat().st_mtime < spec_path.stat().st_mtime:
            raise direct.DirectError("The reel changed after its last render: render again before sending")
        settings = load_settings(root)
        account = settings.direct.instagram
        if instagram is None and scheduler is None:  # real sends keep the token from running out
            renewed = direct.refreshed(account)
            if renewed:
                settings.direct.instagram = account = renewed
                save_settings(root, settings)
        if now:
            ig = instagram or direct.Instagram(account)
            out.link = ig.publish(video, caption_text(spec), progress)
            account = ig.account
        else:
            when = dt.datetime.fromisoformat(entry.when)
            if when <= current:
                raise direct.DirectError("That time has passed: pick a later one, or post it now")
            if when - current > direct.MAX_AHEAD:
                raise direct.DirectError("The scheduler takes posts up to 75 days ahead")
            backend = scheduler or direct.Scheduler(settings.direct)
            if entry.direct_id:  # an earlier try that failed there: don't leave it behind
                with contextlib.suppress(direct.DirectError):
                    backend.remove(entry.direct_id)
                out.direct_id = ""
            post = backend.schedule(video, spec.title, caption_text(spec), when, account, progress)
            out.direct_id = str(post["id"])
    except direct.DirectError as e:
        out.status, out.error = "failed", str(e)
        add_event(out, f"Direct: {e}", current)
        return out
    # Instagram or the scheduler has it by now: nothing below may raise.
    out.channel, out.error = "direct", ""
    who = f" as @{account.username}" if account.username else ""
    if now:
        out.status, out.when = "posted", minutes(current)
        add_event(out, f"Posted to Instagram{who}", current)
    else:
        out.status = "queued"
        add_event(out, f"Queued for Instagram{who}: it posts even if Reel Studio is closed", current)
    return out


def sync_direct(root: Path, *, scheduler: direct.Scheduler | None = None, clock: Clock | None = None) -> bool:
    """Asks the scheduler what became of the posts waiting there and records it. True when something changed."""
    if not any(_in_scheduler(e) for e in load_schedule(root)):
        return False
    posts = {str(p.get("id")): p for p in (scheduler or direct.Scheduler(load_settings(root).direct)).posts()}
    now = (clock or dt.datetime.now)()
    changed: list[str] = []

    def fn(entries: list[ScheduleEntry]) -> list[ScheduleEntry]:
        for e in entries:
            post = posts.get(e.direct_id) if _in_scheduler(e) else None
            state = post.get("status") if post else None
            if state == "published":
                e.status, e.error, e.direct_id = "posted", "", ""
                e.link = str(post.get("permalink") or "")
                add_event(e, "Posted to Instagram by the scheduler", now)
            elif state == "failed":
                e.status, e.error = "failed", str(post.get("error") or "the scheduler couldn't post it")
                add_event(e, f"Direct: {e.error}", now)
            elif state == "cancelled" or (post is None and _in_scheduler(e)):
                e.status, e.direct_id = "planned", ""
                add_event(e, "No longer in the scheduler: back to planned", now)
            else:
                continue
            changed.append(e.id)
        return entries

    update_schedule(root, fn)
    return bool(changed)


def cancel_in_postiz(root: Path, entry: ScheduleEntry, *, client: postiz.Client | None = None,
                     clock: Clock | None = None,
                     on_deleted: Callable[[PostizPost], None] | None = None) -> ScheduleEntry:
    """Deletes the entry's queued Postiz posts; returns a planned copy. Raises PostizError.

    `on_deleted` is called after each post is gone (a 404 counts), so a caller can record progress
    before a later delete fails.
    """
    if not entry.postiz:
        return entry
    if entry.status == "posted":
        raise ValueError("Already posted: delete it on the platform itself")
    client = client or postiz.Client(load_settings(root).postiz)
    for post in entry.postiz:
        client.delete(post.id)
        if on_deleted:
            on_deleted(post)
    out = entry.model_copy(deep=True)
    out.postiz, out.status = [], "planned"
    add_event(out, "Cancelled in Postiz", (clock or dt.datetime.now)())
    return out


def cancel_and_remove(root: Path, entry_id: str, *, client: postiz.Client | None = None,
                      scheduler: direct.Scheduler | None = None, clock: Clock | None = None) -> ScheduleEntry:
    """Removes a scheduled post, cancelling its queued Postiz posts (or its post in Reelcut's scheduler) first.

    Each cancelled post id is dropped from the stored entry as it goes, so if a later cancel fails
    (PostizError) the entry stays, listing only what is still queued, and removing it can be retried.
    """
    entry = find(load_schedule(root), entry_id)
    if entry.postiz and entry.status == "queued":
        def forget(post: PostizPost) -> None:
            def fn(entries: list[ScheduleEntry]) -> list[ScheduleEntry]:
                cur = next((e for e in entries if e.id == entry_id), None)
                if cur is None:
                    return entries
                cur.postiz = [p for p in cur.postiz if p.id != post.id]
                return entries
            update_schedule(root, fn)
        cancel_in_postiz(root, entry, client=client, clock=clock, on_deleted=forget)
    if entry.direct_id and entry.status in ("queued", "failed"):
        (scheduler or direct.Scheduler(load_settings(root).direct)).remove(entry.direct_id)  # DirectError keeps the entry
    remove_entry(root, entry_id)
    return entry
