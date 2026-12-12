"""Schedule page API: the week, planned posts, sending (Postiz or direct, in a job), manual posting, settings."""

from __future__ import annotations

import datetime as dt
import time
from pathlib import Path
from typing import Any

from . import agents, direct, postiz, routes, schedule
from .api_reels import file_url
from .performance import suggest_slots
from .routes import App
from .settings import Settings, load_settings, save_settings
from .spec import PLATFORMS, caption_text, load_spec
from .workspace import reel_dir, slugs

SYNC_EVERY_S = 60.0
POSTIZ_TIMEOUT_S = 900  # a 600 s upload plus the create request
POSTIZ_FIELDS = ("base_url", "channels", "tiktok_method", "tiktok_privacy", "youtube_privacy")


def _reel_info(root: Path, slug: str) -> dict[str, Any]:
    folder = reel_dir(root, slug)
    try:
        spec = load_spec(folder / "spec.json")
        title, platform = spec.title, spec.platform
    except (OSError, ValueError):
        title, platform = slug, ""
    return {"slug": slug, "title": title, "platform": platform, "poster": file_url(root, folder / "out/poster.jpg"),
            "rendered": (folder / "out/reel.mp4").is_file()}


def _entry_view(entry: schedule.ScheduleEntry, reels: dict[str, dict[str, Any]]) -> dict[str, Any]:
    info = reels.get(entry.slug, {"title": entry.slug, "poster": None})
    return {**entry.model_dump(mode="json"), "title": info["title"], "poster": info["poster"]}


_synced: dict[Path, float] = {}


def _sync_direct(root: Path) -> None:
    """What the scheduler did with the posts waiting there, asked at most once a minute (the page polls)."""
    if time.monotonic() - _synced.get(root, -SYNC_EVERY_S) < SYNC_EVERY_S:
        return
    _synced[root] = time.monotonic()
    try:
        schedule.sync_direct(root)
    except ValueError:
        pass  # offline or not set up: show what is known


@routes.get("/api/schedule")
def get_schedule(app: App, query: dict[str, str]) -> dict[str, Any]:
    today = dt.date.today()
    start = dt.date.fromisoformat(query["start"]) if query.get("start") else today
    _sync_direct(app.root)
    entries = schedule.load_schedule(app.root)
    reels = {s: _reel_info(app.root, s) for s in slugs(app.root)}
    days = []
    for i in range(7):
        day = start + dt.timedelta(days=i)
        key = day.isoformat()
        days.append({"date": key, "label": f"{day:%a} {day:%b} {day.day}", "today": day == today,
                     "entries": [_entry_view(e, reels) for e in entries if e.when.startswith(key)]})
    times, source = suggest_slots(app.root)
    s = load_settings(app.root)
    return {"ok": True, "start": start.isoformat(), "days": days, "slots": times, "slots_source": source,
            "next_slot": schedule.next_free_slot(entries, times, dt.datetime.now()), "reels": list(reels.values()),
            "platforms": list(PLATFORMS), "default_platforms": s.default_platforms,
            "postiz_ready": bool(s.postiz.api_key), "channels": sorted(s.postiz.channels),
            "direct": {"username": s.direct.instagram.username if s.direct.instagram.token else "",
                       "scheduler": bool(s.direct.scheduler_url and s.direct.scheduler_key),
                       "platforms": list(direct.PLATFORMS)}}


def default_channel(root: Path) -> str:
    """Direct once an Instagram account is connected, else Postiz."""
    return "direct" if load_settings(root).direct.instagram.token else "postiz"


@routes.post("/api/schedule/add")
def add_entry(app: App, body: dict[str, Any]) -> dict[str, Any]:
    platforms = body.get("platforms") or []
    if not isinstance(platforms, list):
        raise ValueError("platforms must be a list")
    with app.lock:
        entry = schedule.add(app.root, str(body.get("slug", "")), platforms, body.get("when") or None,
                             channel=str(body.get("channel") or default_channel(app.root)), note=str(body.get("note", "")))
    return {"ok": True, "entry": entry.model_dump(mode="json")}


@routes.post("/api/schedule/update")
def update_entry(app: App, body: dict[str, Any]) -> dict[str, Any]:
    changes = {k: v for k, v in body.items() if k != "id"}
    with app.lock:
        changed: list[schedule.ScheduleEntry] = []

        def fn(entries: list[schedule.ScheduleEntry]) -> list[schedule.ScheduleEntry]:
            new = schedule.apply_update(schedule.find(entries, str(body.get("id"))), changes)
            changed.append(new)
            return schedule.replace(entries, new)

        schedule.update_schedule(app.root, fn)
        new = changed[0]
    return {"ok": True, "entry": new.model_dump(mode="json")}


@routes.post("/api/schedule/delete")
def delete_entry(app: App, body: dict[str, Any]) -> dict[str, Any]:
    entry_id = str(body.get("id"))
    schedule.cancel_and_remove(app.root, entry_id)  # network outside any lock; progress is saved per post
    return {"ok": True}


def _send(app: App, body: dict[str, Any], via: str) -> dict[str, Any]:
    entry_id, now = str(body.get("id")), bool(body.get("now"))
    with app.lock:
        entry = schedule.find(schedule.load_schedule(app.root), entry_id)
    if entry.status == "posted" or (entry.status == "queued" and (entry.postiz or entry.direct_id)):
        raise ValueError("This post is already sent")
    name = "Postiz" if via == "postiz" else "Instagram"

    def work(job: Any) -> dict[str, Any]:
        job.write(f"Sending {entry.slug} to {name}")
        try:  # the upload runs without the lock
            sent = (schedule.send_to_postiz(app.root, entry, now=now) if via == "postiz"
                    else schedule.send_direct(app.root, entry, now=now, progress=job.write))
        except Exception as e:  # keep the reason on the entry instead of leaving it as it was
            sent = entry.model_copy(deep=True)
            sent.status, sent.error = "failed", f"{e} (if {name} already took it, check there before retrying)"
            schedule.add_event(sent, f"Failed: {e}")
        schedule.upsert(app.root, sent)  # a post deleted meanwhile is added back, never lost
        if sent.status == "failed":
            return {"ok": False, "errors": [sent.error]}
        queued = "Queued in Postiz" if via == "postiz" else "Queued: it posts by itself at that time"
        return {"ok": True, "message": "Posted" if sent.status == "posted" else queued,
                "entry": sent.model_dump(mode="json")}

    return {"ok": True, "job": app.jobs.start(via, entry_id, work, POSTIZ_TIMEOUT_S).view()}


@routes.post("/api/schedule/postiz")
def send_entry(app: App, body: dict[str, Any]) -> dict[str, Any]:
    return _send(app, body, "postiz")


@routes.post("/api/schedule/direct")
def send_entry_direct(app: App, body: dict[str, Any]) -> dict[str, Any]:
    return _send(app, body, "direct")


@routes.post("/api/schedule/manual")
def manual_post(app: App, body: dict[str, Any]) -> dict[str, Any]:
    with app.lock:
        entry = schedule.find(schedule.load_schedule(app.root), str(body.get("id")))
    folder = reel_dir(app.root, entry.slug)
    spec = load_spec(folder / "spec.json")
    if not (folder / "out/reel.mp4").is_file():
        raise ValueError("Render the reel first")
    agents.open_path(folder / "out")
    return {"ok": True, "caption": caption_text(spec), "first_comment": spec.post.first_comment or ""}


def _hint(secret: str) -> str:
    return f"••••{secret[-4:]}" if secret else ""


def direct_view(s: Settings) -> dict[str, Any]:
    """Never the token or the key themselves: who is connected, and what the old Reelcut could hand over."""
    old = direct.old_reelcut()
    d = s.direct
    return {"username": d.instagram.username if d.instagram.token else "", "token_hint": _hint(d.instagram.token),
            "scheduler_url": d.scheduler_url, "scheduler_key_hint": _hint(d.scheduler_key),
            "reelcut": {"username": old["account"].username if old["account"] else "",
                        "scheduler": bool(old["scheduler_url"] and old["scheduler_key"])}}


def settings_view(s: Settings) -> dict[str, Any]:
    key = s.postiz.api_key
    return {"default_platforms": s.default_platforms, "slots": s.slots, "direct": direct_view(s),
            "postiz": {"base_url": s.postiz.base_url, "key_hint": f"••••{key[-4:]}" if key else "",
                       "channels": {p: c.model_dump() for p, c in s.postiz.channels.items()},
                       "tiktok_method": s.postiz.tiktok_method, "tiktok_privacy": s.postiz.tiktok_privacy,
                       "youtube_privacy": s.postiz.youtube_privacy}}


@routes.get("/api/settings")
def get_settings(app: App, query: dict[str, str]) -> dict[str, Any]:
    return {"ok": True, **settings_view(load_settings(app.root))}


@routes.post("/api/settings")
def set_settings(app: App, body: dict[str, Any]) -> dict[str, Any]:
    given = body.get("postiz") or {}
    if not isinstance(given, dict):
        raise ValueError("postiz must be an object")
    with app.lock:
        data = load_settings(app.root).model_dump()
        data["postiz"].update({k: v for k, v in given.items() if k in POSTIZ_FIELDS})
        key = str(given.get("api_key") or "").strip()
        if key:
            data["postiz"]["api_key"] = key
        if given.get("clear_key"):
            data["postiz"]["api_key"] = ""
        scheduler = body.get("scheduler") or {}
        if not isinstance(scheduler, dict):
            raise ValueError("scheduler must be an object")
        if "url" in scheduler:
            data["direct"]["scheduler_url"] = str(scheduler["url"] or "")
        if str(scheduler.get("key") or "").strip():
            data["direct"]["scheduler_key"] = str(scheduler["key"]).strip()
        for name in ("default_platforms", "slots"):
            if name in body:
                data[name] = body[name]
        new = Settings.model_validate(data)
        save_settings(app.root, new)
    return {"ok": True, **settings_view(new)}


@routes.post("/api/postiz/channels")
def postiz_channels(app: App, body: dict[str, Any]) -> dict[str, Any]:
    found = postiz.Client(load_settings(app.root).postiz).integrations()
    return {"ok": True, "channels": [c for c in found if c["platform"]]}


def _save_direct(app: App, change: Any) -> dict[str, Any]:
    with app.lock:
        s = load_settings(app.root)
        change(s)
        save_settings(app.root, s)
    return {"ok": True, **direct_view(s)}


@routes.post("/api/direct/connect")
def direct_connect(app: App, body: dict[str, Any]) -> dict[str, Any]:
    """Checks a pasted Instagram token with Instagram and keeps it. The scheduler is taken from the old
    Reelcut when none is set, so scheduled posts work without typing its address and key again."""
    account = direct.connect(str(body.get("token") or ""))  # the network call, outside the lock

    def change(s: Settings) -> None:
        s.direct.instagram = account
        _adopt_scheduler(s)

    return _save_direct(app, change)


def _adopt_scheduler(s: Settings) -> None:
    old = direct.old_reelcut()
    if not (s.direct.scheduler_url and s.direct.scheduler_key) and old["scheduler_url"] and old["scheduler_key"]:
        s.direct.scheduler_url, s.direct.scheduler_key = old["scheduler_url"], old["scheduler_key"]


@routes.post("/api/direct/import")
def direct_import(app: App, body: dict[str, Any]) -> dict[str, Any]:
    """Takes over the Instagram account (and scheduler) the old Reelcut is connected to."""
    old = direct.old_reelcut()
    if old["account"] is None:
        raise ValueError("The old Reelcut has no Instagram account connected on this computer")

    def change(s: Settings) -> None:
        s.direct.instagram = old["account"]
        _adopt_scheduler(s)

    return _save_direct(app, change)


@routes.post("/api/direct/disconnect")
def direct_disconnect(app: App, body: dict[str, Any]) -> dict[str, Any]:
    def change(s: Settings) -> None:
        s.direct.instagram = type(s.direct.instagram)()

    return _save_direct(app, change)
