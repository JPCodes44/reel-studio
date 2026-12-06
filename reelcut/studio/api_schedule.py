"""Schedule page API: the week, planned posts, Postiz sending (in a job), manual posting, settings."""

from __future__ import annotations

import datetime as dt
from pathlib import Path
from typing import Any

from . import agents, postiz, routes, schedule
from .api_reels import file_url
from .performance import suggest_slots
from .routes import App
from .settings import Settings, load_settings, save_settings
from .spec import PLATFORMS, caption_text, load_spec
from .workspace import reel_dir, slugs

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


@routes.get("/api/schedule")
def get_schedule(app: App, query: dict[str, str]) -> dict[str, Any]:
    today = dt.date.today()
    start = dt.date.fromisoformat(query["start"]) if query.get("start") else today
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
            "postiz_ready": bool(s.postiz.api_key), "channels": sorted(s.postiz.channels)}


@routes.post("/api/schedule/add")
def add_entry(app: App, body: dict[str, Any]) -> dict[str, Any]:
    platforms = body.get("platforms") or []
    if not isinstance(platforms, list):
        raise ValueError("platforms must be a list")
    with app.lock:
        entry = schedule.add(app.root, str(body.get("slug", "")), platforms, body.get("when") or None,
                             channel=str(body.get("channel", "postiz")), note=str(body.get("note", "")))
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


@routes.post("/api/schedule/postiz")
def send_entry(app: App, body: dict[str, Any]) -> dict[str, Any]:
    entry_id, now = str(body.get("id")), bool(body.get("now"))
    with app.lock:
        entry = schedule.find(schedule.load_schedule(app.root), entry_id)
    if entry.status == "posted" or (entry.status == "queued" and entry.postiz):
        raise ValueError("This post is already sent")

    def work(job: Any) -> dict[str, Any]:
        job.write(f"Uploading {entry.slug} to Postiz")
        try:
            sent = schedule.send_to_postiz(app.root, entry, now=now)  # the upload runs without the lock
        except Exception as e:  # keep the reason on the entry instead of leaving it as it was
            sent = entry.model_copy(deep=True)
            sent.status, sent.error = "failed", f"{e} (if Postiz already took it, check there before retrying)"
            schedule.add_event(sent, f"Failed: {e}")
        schedule.upsert(app.root, sent)  # a post deleted meanwhile is added back, never lost
        if sent.status == "failed":
            return {"ok": False, "errors": [sent.error]}
        return {"ok": True, "message": "Posted" if sent.status == "posted" else "Queued in Postiz",
                "entry": sent.model_dump(mode="json")}

    return {"ok": True, "job": app.jobs.start("postiz", entry_id, work, POSTIZ_TIMEOUT_S).view()}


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


def settings_view(s: Settings) -> dict[str, Any]:
    key = s.postiz.api_key
    return {"default_platforms": s.default_platforms, "slots": s.slots,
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
