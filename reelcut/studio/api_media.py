"""Media page API: files in media/, thumbnails, transcription and silences in the background, the speech model."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any
from urllib.parse import quote

from ..media import MediaError
from . import agents, routes
from .probecache import cached_probe
from .routes import App, FileReply
from .settings import Settings, discover_whisper_model, load_settings, save_settings, whisper_model
from .thumbs import kind_of, make_thumb
from .words import (find_silences, load_sidecar_words, silences_sidecar, transcribe_media, transcribe_reel,
                    words_sidecar)
from .workspace import check_slug, media_path, media_rel, reel_dir

TRANSCRIBE_TIMEOUT_S = 1800
SILENCES_TIMEOUT_S = 600
SIDECARS = (".words.json", ".silences.json")


def media_files(root: Path) -> list[Path]:
    base = root / "media"
    out = []
    for p in sorted(base.rglob("*")):
        rel = p.relative_to(base)
        if p.is_file() and (root / "media").resolve() in p.resolve().parents and not any(part.startswith(".") for part in rel.parts) and not p.name.endswith(SIDECARS):
            out.append(p)
    return out


def _file_item(root: Path, p: Path) -> dict[str, Any]:
    kind, rel = kind_of(p), media_rel(root, p)
    item: dict[str, Any] = {"rel": rel, "kind": kind, "size": p.stat().st_size, "duration": None, "width": None,
                            "height": None, "words": None, "silences": None,
                            "thumb": f"/thumb?rel={quote(rel)}" if kind in ("video", "image") else None}
    if kind in ("video", "audio", "image"):
        try:
            info = cached_probe(str(p))
            item.update(duration=None if kind == "image" else round(info.duration, 3),
                        width=info.width or None, height=info.height or None)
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


@routes.get("/api/media")
def list_media(app: App, query: dict[str, str]) -> dict[str, Any]:
    s = load_settings(app.root)
    return {"ok": True, "root": str(app.root / "media"), "files": [_file_item(app.root, p) for p in media_files(app.root)],
            "whisper_model": s.whisper_model, "whisper_language": s.whisper_language,
            "model_in_use": whisper_model(s), "discovered": discover_whisper_model()}


@routes.get("/thumb")
def thumb(app: App, query: dict[str, str]) -> FileReply:
    path = media_path(app.root, query.get("rel", ""))
    out = make_thumb(app.root, path) if path.is_file() else None
    if out is None:
        raise ValueError("no thumbnail for this file")
    return FileReply(out, "image/jpeg")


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
    agents.open_path(app.root / "media")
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
