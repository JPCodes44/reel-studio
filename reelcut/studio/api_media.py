"""Media page API: files in the media folder, thumbnails, transcription and silences in the background, the speech model."""

from __future__ import annotations

import json
import mimetypes
import os
import shutil
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any
from urllib.parse import quote

from ..media import MediaError
from . import agents, probecache, routes
from .peaks import make_peaks
from .probecache import cached_probe
from .routes import App, FileReply
from .settings import Settings, discover_whisper_model, load_settings, save_settings, whisper_model
from .thumbs import kind_of, make_scrub, make_thumb
from .words import (find_silences, load_sidecar_words, silences_sidecar, transcribe_media, transcribe_reel,
                    words_sidecar)
from .workspace import atomic_write, check_slug, media_dir, media_path, media_rel, reel_dir

TRANSCRIBE_TIMEOUT_S = 1800
SILENCES_TIMEOUT_S = 600
SIDECARS = (".words.json", ".silences.json")


def media_files(root: Path) -> list[Path]:
    base = media_dir(root)
    out = []
    for p in sorted(base.rglob("*")):
        rel = p.relative_to(base)
        if p.is_file() and base in p.resolve().parents and not any(part.startswith(".") for part in rel.parts) and not p.name.endswith(SIDECARS):
            out.append(p)
    return out


def link_storyboard_videos(root: Path) -> None:
    """Finished storyboard reels show up in Media by themselves: every MP4 that sits directly in a storyboard's
    folder is hard-linked (copied when a link is not possible) to storyboards/<slug>/ in the media folder.
    Only the top of the folder counts: scene clips and work files in its subfolders stay out of the list.
    A remix result (an MP4 directly in the storyboard's remix/ folder) is linked the same way, to
    storyboards/<slug>/remix/; the cut of the reel it was made from (source*.mp4) is a work file and stays out."""
    boards = root / "storyboards"
    if not boards.is_dir():
        return
    remixes = [p for p in boards.glob("*/remix/*.mp4") if not p.name.lower().startswith("source")]
    for src in sorted([*boards.glob("*/*.mp4"), *remixes]):
        dst = media_dir(root) / src.relative_to(root)
        try:
            if dst.is_file() and (dst.samefile(src) or (dst.stat().st_size, dst.stat().st_mtime_ns) == (src.stat().st_size, src.stat().st_mtime_ns)):
                continue
            dst.parent.mkdir(parents=True, exist_ok=True)
            dst.unlink(missing_ok=True)
            try:
                os.link(src, dst)
            except OSError:
                shutil.copy2(src, dst)
        except OSError:
            continue  # one unreadable file must not empty the list


def _file_item(root: Path, p: Path) -> dict[str, Any]:
    kind, rel = "reel" if p.suffix.lower() == ".reel" else kind_of(p), media_rel(root, p)
    item: dict[str, Any] = {"rel": rel, "kind": kind, "size": p.stat().st_size, "modified": p.stat().st_mtime, "duration": None, "width": None,
                            "height": None, "audio": None, "words": None, "silences": None,
                            "thumb": f"/thumb?rel={quote(rel)}" if kind in ("video", "image") else None}
    if kind in ("video", "audio", "image"):
        try:
            info = cached_probe(str(p))
            item.update(duration=None if kind == "image" else round(info.duration, 3),
                        width=info.width or None, height=info.height or None, audio=info.has_audio)
        except MediaError:
            item["error"] = "unreadable"
    side = words_sidecar(p)
    if side.is_file():
        try:
            found = load_sidecar_words(side)
            item["words"] = {"count": len(found), "preview": " ".join(w["text"] for w in found[:40])}
        except (OSError, ValueError, KeyError, TypeError):
            item["words"] = {"count": 0, "preview": "(unreadable words file)"}
    side = silences_sidecar(p)
    if side.is_file():
        try:
            data = json.loads(side.read_text(encoding="utf-8"))
            item["silences"] = {"count": len(data.get("silences", [])), "keep": len(data.get("keep", []))}
        except (OSError, ValueError):
            pass
    return item


def sidebar_items(items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """What the Reels page's Media list shows: MP4s that have sound, and Reelcut projects (.reel), newest first."""
    return [{"rel": f["rel"], "kind": f["kind"], "duration": f["duration"], "thumb": f["thumb"], **({"error": f["error"]} if "error" in f else {})}
            for f in sorted(items, key=lambda f: -f["modified"])
            if f["kind"] == "reel" or (f["kind"] == "video" and f["audio"] and f["rel"].lower().endswith(".mp4"))]


def sound_items(items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """What the Reels page's Audio list shows: the sound files (MP3s and the like), newest first."""
    return [{"rel": f["rel"], "duration": f["duration"], **({"error": f["error"]} if "error" in f else {})}
            for f in sorted(items, key=lambda f: -f["modified"]) if f["kind"] == "audio"]


def boot_file(root: Path) -> Path:
    return root / ".cache/media-boot.js"


def write_boot(root: Path, items: list[dict[str, Any]]) -> None:
    """The Media list as a script the page loads before anything else, so it is there with the page:
    no request to wait for, also right after a restart."""
    body = "window.RS_MEDIA = " + json.dumps({"root": str(media_dir(root)), "files": sidebar_items(items), "sounds": sound_items(items)}).replace("</", "<\\/") + ";\n"
    try:
        atomic_write(boot_file(root), body)
    except OSError:
        pass  # the page falls back to asking for the list


@routes.get("/boot/media.js")
def boot_media(app: App, query: dict[str, str]) -> FileReply:
    file = boot_file(app.root)
    if not file.is_file():
        list_media(app, {})  # first run ever: build it now
    return FileReply(file, "text/javascript; charset=utf-8")


@routes.get("/api/media")
def list_media(app: App, query: dict[str, str]) -> dict[str, Any]:
    s = load_settings(app.root)
    link_storyboard_videos(app.root)
    files = media_files(app.root)
    with ThreadPoolExecutor(8) as pool:  # a big folder (~/Videos): probe new files side by side, the cache keeps them
        items = list(pool.map(lambda p: _file_item(app.root, p), files))
    probecache.save()
    write_boot(app.root, items)
    return {"ok": True, "root": str(media_dir(app.root)), "files": items, "sidebar": sidebar_items(items), "sounds": sound_items(items),
            "whisper_model": s.whisper_model, "whisper_language": s.whisper_language,
            "model_in_use": whisper_model(s), "discovered": discover_whisper_model()}


@routes.get("/thumb")
def thumb(app: App, query: dict[str, str]) -> FileReply:
    path = media_path(app.root, query.get("rel", ""))
    out = make_thumb(app.root, path) if path.is_file() else None
    if out is None:
        raise ValueError("no thumbnail for this file")
    return FileReply(out, "image/jpeg")


@routes.get("/media/scrub")
def media_scrub(app: App, query: dict[str, str]) -> FileReply:
    """A video's scrub copy (small, silent, every frame a keyframe): what the Reels page shows while a clip's
    edge or the playhead is dragged, so the picture keeps up with the pointer. Made on first use, then cached."""
    path = media_path(app.root, query.get("rel", ""))
    out = make_scrub(app.root, path) if path.is_file() else None
    if out is None:
        raise ValueError("no scrub copy for this file")
    return FileReply(out, "video/mp4")


@routes.get("/media/file")
def media_file(app: App, query: dict[str, str]) -> FileReply:
    """A video, photo or sound from the media folder as it is, so the Reels page can play clips before any
    render and sounds before they are used."""
    path = media_path(app.root, query.get("rel", ""))
    if not path.is_file() or kind_of(path) not in ("video", "image", "audio"):
        raise ValueError("not a video, photo or sound in the media folder")
    return FileReply(path, mimetypes.guess_type(path.name)[0] or "application/octet-stream")


@routes.get("/api/media/peaks")
def media_peaks(app: App, query: dict[str, str]) -> dict[str, Any]:
    """The sound of a media file as a waveform, for the timeline's audio row."""
    path = media_path(app.root, query.get("rel", ""))
    if not path.is_file() or kind_of(path) not in ("video", "audio"):
        return {"ok": True, "rate": 0, "peaks": []}
    return {"ok": True, **make_peaks(app.root, path)}


def _existing(app: App, rel: object) -> str:
    rel = str(rel or "")
    if not media_path(app.root, rel).is_file():
        raise ValueError(f"media/{rel} doesn't exist")
    return rel


@routes.post("/api/media/transcribe")
def media_transcribe(app: App, body: dict[str, Any]) -> dict[str, Any]:
    rel = _existing(app, body.get("rel"))

    def work(job: Any) -> dict[str, Any]:
        n = len(load_sidecar_words(transcribe_media(app.root, rel, load_settings(app.root))))
        return {"ok": True, "words": n, "message": f"{n} words"}

    return {"ok": True, "job": app.jobs.start("transcribe", rel, work, TRANSCRIBE_TIMEOUT_S).view()}


@routes.post("/api/media/silences")
def media_silences(app: App, body: dict[str, Any]) -> dict[str, Any]:
    rel = _existing(app, body.get("rel"))
    threshold, least = float(body.get("threshold_db", -35.0)), float(body.get("min_silence", 0.4))
    if not -80 <= threshold <= -5 or not 0.1 <= least <= 5:
        raise ValueError("threshold must be -80..-5 dB and the shortest silence 0.1..5 s")

    def work(job: Any) -> dict[str, Any]:
        side = find_silences(app.root, rel, threshold_db=threshold, min_silence=least)
        n = len(json.loads(side.read_text(encoding="utf-8"))["silences"])
        return {"ok": True, "silences": n, "message": f"{n} silences"}

    return {"ok": True, "job": app.jobs.start("silences", rel, work, SILENCES_TIMEOUT_S).view()}


@routes.post("/api/reel/transcribe")
def reel_transcribe(app: App, body: dict[str, Any]) -> dict[str, Any]:
    slug = check_slug(body.get("slug"))
    if not (reel_dir(app.root, slug) / "spec.json").is_file():
        raise ValueError(f"there is no reel named {slug}")
    force = bool(body.get("force"))

    def work(job: Any) -> dict[str, Any]:
        n = transcribe_reel(app.root, slug, load_settings(app.root), progress=job.set_progress, force=force)
        return {"ok": True, "words": n, "message": f"{n} words"}

    return {"ok": True, "job": app.jobs.start("transcribe", f"reel:{slug}", work, TRANSCRIBE_TIMEOUT_S).view()}


@routes.post("/api/media/open")
def media_open(app: App, body: dict[str, Any]) -> dict[str, Any]:
    agents.open_path(media_dir(app.root))
    return {"ok": True}


@routes.post("/api/settings/whisper")
def whisper_setting(app: App, body: dict[str, Any]) -> dict[str, Any]:
    model = str(body.get("model", "")).strip()
    if model and not Path(model).expanduser().is_file():
        raise ValueError(f"{model} doesn't exist")
    with app.lock:
        s = load_settings(app.root)
        s = Settings.model_validate({**s.model_dump(), "whisper_model": str(Path(model).expanduser()) if model else "",
                                     "whisper_language": str(body.get("language", s.whisper_language))})
        save_settings(app.root, s)
    return {"ok": True, "model_in_use": whisper_model(s)}
