"""Storyboards page API: scene-by-scene plans with photos and one music track, and the library they are dragged from."""

from __future__ import annotations

import mimetypes
from typing import Any
from urllib.parse import quote

from . import creators, makeviral, routes, skills, storyboards
from .peaks import make_peaks
from .routes import App, FileReply
from .thumbs import make_thumb

PAGE = 120  # library images per request
SOUND = {".mp3": "audio/mpeg", ".m4a": "audio/mp4", ".aac": "audio/aac", ".wav": "audio/wav", ".flac": "audio/flac",
         ".ogg": "audio/ogg", ".opus": "audio/ogg"}


def _view(app: App, slug: str, board: dict[str, Any]) -> dict[str, Any]:
    return {"slug": slug, **board, "dir": str(storyboards.board_dir(app.root, slug))}


def _thumb(app: App, path) -> FileReply:
    out = make_thumb(app.root, path)
    if out is None:
        raise ValueError("no thumbnail for this file")
    return FileReply(out, "image/jpeg")


@routes.get("/api/storyboards")
def list_storyboards(app: App, query: dict[str, str]) -> dict[str, Any]:
    return {"ok": True, "storyboards": storyboards.listing(app.root)}


@routes.get("/api/storyboard")
def get_storyboard(app: App, query: dict[str, str]) -> dict[str, Any]:
    slug = query.get("slug", "")
    return {"ok": True, "storyboard": _view(app, slug, storyboards.load(app.root, slug))}


@routes.post("/api/storyboard/new")
def new_storyboard(app: App, body: dict[str, Any]) -> dict[str, Any]:
    with app.lock:
        slug = storyboards.create(app.root, body.get("title") or "Untitled storyboard")
    return {"ok": True, "slug": slug, "storyboard": _view(app, slug, storyboards.load(app.root, slug))}


@routes.post("/api/storyboard/save")
def save_storyboard(app: App, body: dict[str, Any]) -> dict[str, Any]:
    slug = str(body.get("slug", ""))
    with app.lock:
        board = storyboards.save(app.root, slug, body.get("title"), body.get("scenes"), body.get("setup"), body.get("skills"), body.get("remix"))
        for name in board["skills"]:  # a ticked skill is one Claude and Codex have
            skills.enable(app.root, name)
    return {"ok": True, "storyboard": _view(app, slug, board)}


@routes.get("/api/storyboard/skills")
def list_skills(app: App, query: dict[str, str]) -> dict[str, Any]:
    """The style skills a storyboard can tick, and where they are kept."""
    return {"ok": True, "skills": skills.catalogue(app.root), "dir": str(skills.base(app.root))}


@routes.post("/api/storyboard/skills/open")
def open_skills(app: App, body: dict[str, Any]) -> dict[str, Any]:
    from . import agents

    skills.seed(app.root)
    agents.open_path(skills.base(app.root))
    return {"ok": True}


@routes.get("/api/storyboard/trends")
def list_trends(app: App, query: dict[str, str]) -> dict[str, Any]:
    """Trending reel formats to take as a reference reel: MakeViral's free template list, each with an example video.
    A problem reaching it comes back as `error` (with the last good answer, if any), never as a failed request."""
    return {"ok": True, **makeviral.trends(query.get("query", ""), query.get("limit", 20))}


def _creators(app: App) -> dict[str, Any]:
    acct = creators.account()
    return {"ok": True, "connected": acct is not None, "account": acct["username"] if acct else "", "creators": creators.saved(app.root)}


@routes.get("/api/storyboard/creators")
def list_creators(app: App, query: dict[str, str]) -> dict[str, Any]:
    """The saved creators whose reels can be browsed as reference reels, and whether creator lookup is set up."""
    return _creators(app)


@routes.post("/api/storyboard/creators")
def edit_creators(app: App, body: dict[str, Any]) -> dict[str, Any]:
    """Adds a creator to the list (after checking Instagram can read the account), or with remove: true takes one off."""
    name = creators.clean(body.get("username"))
    if body.get("remove") is True:
        with app.lock:
            creators.remove(app.root, name)
        return _creators(app)
    found = creators.reels(name)  # outside the lock: it asks Instagram
    if found.get("connected") is False:
        raise ValueError("creator lookup isn't set up on this computer")
    if found.get("error") and not found.get("stale"):
        raise ValueError(found["error"])
    with app.lock:
        creators.add(app.root, name)
    return _creators(app)


@routes.get("/api/storyboard/creator")
def creator_reels(app: App, query: dict[str, str]) -> dict[str, Any]:
    """One creator's recent reels, newest first. A problem reaching Instagram comes back as `error`."""
    return {"ok": True, **creators.reels(query.get("username"), query.get("after", ""), query.get("fresh") == "1")}


@routes.post("/api/storyboard/attach")
def attach_image(app: App, body: dict[str, Any]) -> dict[str, Any]:
    slug = str(body.get("slug", ""))
    with app.lock:
        board, name = storyboards.attach(app.root, slug, body.get("scene"), body.get("source"), body.get("rel"))
    return {"ok": True, "name": name, "storyboard": _view(app, slug, board)}


@routes.post("/api/storyboard/delete")
def delete_storyboard(app: App, body: dict[str, Any]) -> dict[str, Any]:
    with app.lock:
        trash = storyboards.delete(app.root, str(body.get("slug", "")))
    return {"ok": True, "trash": str(trash)}


@routes.get("/api/storyboard/library")
def library(app: App, query: dict[str, str]) -> dict[str, Any]:
    source, kind = query.get("source", ""), query.get("kind", "image")
    if kind not in storyboards.KINDS:
        raise ValueError("kind must be image or audio")
    if source not in ("", *storyboards.KINDS[kind][1]):
        raise ValueError(f"source must be one of {', '.join(storyboards.KINDS[kind][1])}")
    offset, limit = max(0, int(query.get("offset", 0))), min(500, max(1, int(query.get("limit", PAGE))))
    items = storyboards.library(source, kind)
    link = "/api/storyboard/thumb" if kind == "image" else "/api/storyboard/audio"
    page = [{**i, "thumb" if kind == "image" else "url": f"{link}?source={i['source']}&rel={quote(i['rel'])}"}
            for i in items[offset:offset + limit]]
    return {"ok": True, "total": len(items), "offset": offset, "images": page,
            "folders": {k: str(v) for k, v in storyboards.library_dirs().items()}}


@routes.get("/api/storyboard/thumb")
def library_thumb(app: App, query: dict[str, str]) -> FileReply:
    return _thumb(app, storyboards.library_path(query.get("source"), query.get("rel")))


@routes.get("/api/storyboard/image")
def scene_image(app: App, query: dict[str, str]) -> FileReply:
    path = storyboards.image_path(app.root, query.get("slug", ""), query.get("name"))
    if query.get("thumb"):
        return _thumb(app, path)
    return FileReply(path, mimetypes.guess_type(path.name)[0] or "application/octet-stream")


@routes.post("/api/storyboard/music")
def set_music(app: App, body: dict[str, Any]) -> dict[str, Any]:
    """Sets the storyboard's music from a library sound; without one, takes the music off."""
    slug = str(body.get("slug", ""))
    with app.lock:
        if body.get("rel") is None and body.get("source") is None:
            board = storyboards.clear_music(app.root, slug)
        else:
            board = storyboards.set_music(app.root, slug, body.get("source"), body.get("rel"))
    return {"ok": True, "storyboard": _view(app, slug, board)}


@routes.post("/api/storyboard/music/trim")
def trim_music(app: App, body: dict[str, Any]) -> dict[str, Any]:
    """Which part of the music the reel uses: start and end in seconds (no end: to the end of the track)."""
    slug = str(body.get("slug", ""))
    with app.lock:
        board = storyboards.trim_music(app.root, slug, body.get("start"), body.get("end"))
    return {"ok": True, "storyboard": _view(app, slug, board)}


@routes.get("/api/storyboard/music/peaks")
def music_peaks(app: App, query: dict[str, str]) -> dict[str, Any]:
    """The music as a waveform (peaks per second and 0..100 levels) and its length in seconds."""
    data = make_peaks(app.root, storyboards.music_path(app.root, query.get("slug", "")))
    return {"ok": True, **data, "duration": round(len(data["peaks"]) / data["rate"], 2) if data["rate"] else 0}


@routes.get("/api/storyboard/music/file")
def music_file(app: App, query: dict[str, str]) -> FileReply:
    path = storyboards.music_path(app.root, query.get("slug", ""))
    return FileReply(path, SOUND.get(path.suffix, "application/octet-stream"))


@routes.get("/api/storyboard/audio")
def library_audio(app: App, query: dict[str, str]) -> FileReply:
    path = storyboards.library_path(query.get("source"), query.get("rel"), "audio")
    return FileReply(path, SOUND.get(path.suffix.lower(), "application/octet-stream"))


routes.BODY_LIMIT["/api/storyboard/import"] = 40 << 20  # a dropped picture arrives as a data: URL


@routes.post("/api/storyboard/import")
def import_image(app: App, body: dict[str, Any]) -> dict[str, Any]:
    """Adds a picture dragged in from a web page or the file manager: the first of `sources` that is one."""
    slug = str(body.get("slug", ""))
    data = storyboards.fetch_image(body.get("sources"))  # the download happens outside the lock
    with app.lock:
        board, name = storyboards.attach_bytes(app.root, slug, body.get("scene"), data)
    return {"ok": True, "name": name, "storyboard": _view(app, slug, board)}
