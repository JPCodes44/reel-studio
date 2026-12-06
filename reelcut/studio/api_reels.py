"""Reels page API: the list, one reel's detail, small edits, renders and the agent buttons."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

from ..core import constants as C
from ..media import MediaError
from . import agents, routes
from .lint import Issue, has_errors, lint, safe_zone
from .probecache import cached_probe
from .render import render_reel
from .routes import App
from .schedule import load_schedule
from .spec import ReelSpec, caption_text, load_spec, revisions, save_spec
from .workspace import check_slug, media_path, media_rel, reel_dir, slugs

RENDER_TIMEOUT_S = 1800
EDITABLE = re.compile(
    r"title|post\.(caption|hashtags|first_comment)|captions\.(y|style|source)|look"
    r"|texts\.\d+\.(text|at|duration|x|y|size|color|entrance|style)"
    r"|clips\.\d+\.(start|end|speed|zoom|pan_x|pan_y|volume|transition|transition_seconds)"
    r"|overlays\.\d+\.(at|duration|start|x|y|scale)|music\.(volume|start|duck)")


def file_url(root: Path, path: Path) -> str | None:
    if not path.is_file():
        return None
    return f"/files/{path.relative_to(root).as_posix()}?v={path.stat().st_mtime_ns}"


def reel_status(root: Path, slug: str, issues: list[Issue], fresh: bool) -> str:
    try:
        planned = [e for e in load_schedule(root) if e.slug == slug]
    except ValueError:  # a broken schedule.json shows on the Schedule page, not here
        planned = []
    if any(e.status == "posted" for e in planned):
        return "posted"
    if any(e.status in ("planned", "queued") for e in planned):
        return "scheduled"
    if has_errors(issues):
        return "draft"
    return "rendered" if fresh else "linted"


def _load(root: Path, slug: object) -> tuple[Path, ReelSpec]:
    folder = reel_dir(root, check_slug(slug))
    if not (folder / "spec.json").is_file():
        raise ValueError(f"there is no reel named {slug}")
    return folder, load_spec(folder / "spec.json")


def _summary(root: Path, slug: str) -> tuple[dict[str, Any], ReelSpec | None, list[Issue]]:
    folder = reel_dir(root, slug)
    spec_path = folder / "spec.json"
    item: dict[str, Any] = {"slug": slug, "updated": spec_path.stat().st_mtime}
    try:
        spec = load_spec(spec_path)
    except (OSError, ValueError) as e:
        item.update(title=slug, platform="", status="broken", spec_error=str(e), errors=1, warnings=0,
                    poster=None, video=None, stale=False, is_draft=False)
        return item, None, []
    issues = lint(spec, root, slug)
    reel, draft = folder / "out/reel.mp4", folder / "out/draft.mp4"
    fresh = reel.is_file() and reel.stat().st_mtime >= spec_path.stat().st_mtime
    item.update(
        title=spec.title, platform=spec.platform, status=reel_status(root, slug, issues, fresh),
        stale=reel.is_file() and not fresh,
        errors=sum(i.level == "error" for i in issues), warnings=sum(i.level == "warning" for i in issues),
        poster=file_url(root, folder / "out/poster.jpg"),
        video=file_url(root, reel) or file_url(root, draft), is_draft=not reel.is_file() and draft.is_file(),
    )
    return item, spec, issues


def summary(root: Path, slug: str) -> dict[str, Any]:
    return _summary(root, slug)[0]


def patch_spec(spec: ReelSpec, path: object, value: Any) -> ReelSpec:
    if not isinstance(path, str) or not EDITABLE.fullmatch(path):
        raise ValueError(f"{path!r} can't be edited here")
    data = spec.model_dump(mode="json")
    keys = path.split(".")
    target: Any = data
    for key in keys[:-1]:
        if isinstance(target, list):
            index = int(key)
            if not 0 <= index < len(target):
                raise ValueError(f"{path}: there is no item {index + 1}")
            target = target[index]
        else:
            if target.get(key) is None:
                raise ValueError(f"{path}: the reel has no {key}")
            target = target[key]
    if keys[-1] == "hashtags" and isinstance(value, str):
        value = value.replace(",", " ").split()
    target[keys[-1]] = value
    return ReelSpec.model_validate(data)


@routes.get("/api/reels")
def list_reels(app: App, query: dict[str, str]) -> dict[str, Any]:
    items = [summary(app.root, s) for s in slugs(app.root)]
    return {"ok": True, "reels": sorted(items, key=lambda r: r["updated"], reverse=True), "agents": agents.available()}


@routes.get("/api/reel")
def reel_detail(app: App, query: dict[str, str]) -> dict[str, Any]:
    folder, _ = _load(app.root, query.get("slug"))
    item, spec, issues = _summary(app.root, folder.name)
    if spec is None:
        raise ValueError(item["spec_error"])
    left, top, right, bottom = safe_zone(spec.platform)
    return {"ok": True, **item, "spec": spec.model_dump(mode="json"), "issues": [i.as_dict() for i in issues],
            "caption_text": caption_text(spec), "revisions": len(revisions(folder)),
            "has_words": (folder / "words.json").is_file(),
            "safe": {"left": left / C.WIDTH, "top": top / C.HEIGHT, "right": right / C.WIDTH,
                     "bottom": bottom / C.HEIGHT}}


@routes.post("/api/reel/patch")
def reel_patch(app: App, body: dict[str, Any]) -> dict[str, Any]:
    with app.lock:
        folder, spec = _load(app.root, body.get("slug"))
        new = patch_spec(spec, body.get("path"), body.get("value"))
        save_spec(folder, new)
    return {"ok": True, "issues": [i.as_dict() for i in lint(new, app.root, folder.name)]}


CLIP_DEFAULT_SECONDS = 5.0
STILL_SECONDS = 3.0


def _index(value: object, size: int, what: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or not 0 <= value < size:
        raise ValueError(f"{what} {value!r} is out of range (the reel has {size} clip{'s' if size != 1 else ''})")
    return value


def new_clip(root: Path, file: object) -> dict[str, Any]:
    """A fresh clip for media/<file>: up to 5 s of a video, 3 s of a photo."""
    if not isinstance(file, str):
        raise ValueError("file must be a media file name")
    path = media_path(root, file)  # refuses names that climb out of media/
    if not path.is_file():
        raise ValueError(f"media/{file} doesn't exist")
    try:
        info = cached_probe(str(path))
    except MediaError as e:
        raise ValueError(f"media/{file} can't be read: {e}") from None
    if not info.has_video:
        raise ValueError(f"media/{file} has no picture, so it can't be a clip")
    end = STILL_SECONDS if info.still else min(info.duration, CLIP_DEFAULT_SECONDS)
    return {"file": media_rel(root, path), "start": 0.0, "end": round(end, 3)}


def edit_clips(root: Path, spec: ReelSpec, body: dict[str, Any]) -> ReelSpec:
    data = spec.model_dump(mode="json")
    clips: list[dict[str, Any]] = data["clips"]
    op = body.get("op")
    if op == "add":
        at = body.get("index")
        at = len(clips) if at is None else at
        if isinstance(at, bool) or not isinstance(at, int) or not 0 <= at <= len(clips):
            raise ValueError(f"index {at!r} is out of range (the reel has {len(clips)} clips)")
        clips.insert(at, new_clip(root, body.get("file")))
    elif op == "move":
        src = _index(body.get("from"), len(clips), "from")
        dst = _index(body.get("to"), len(clips), "to")
        clips.insert(dst, clips.pop(src))
    elif op == "remove":
        del clips[_index(body.get("index"), len(clips), "index")]
    else:
        raise ValueError(f"op must be add, move or remove, not {op!r}")
    return ReelSpec.model_validate(data)


@routes.post("/api/reel/clips")
def reel_clips(app: App, body: dict[str, Any]) -> dict[str, Any]:
    with app.lock:
        folder, spec = _load(app.root, body.get("slug"))
        new = edit_clips(app.root, spec, body)
        save_spec(folder, new)
    return {"ok": True, "issues": [i.as_dict() for i in lint(new, app.root, folder.name)]}


@routes.post("/api/reel/render")
def reel_render(app: App, body: dict[str, Any]) -> dict[str, Any]:
    folder, _ = _load(app.root, body.get("slug"))
    slug, draft = folder.name, bool(body.get("draft"))

    def work(job: Any) -> dict[str, Any]:
        result = render_reel(app.root, slug, draft=draft, progress=job.set_progress, timeout=RENDER_TIMEOUT_S / 2)
        for w in result.warnings:
            job.write(f"warning: {w}")
        return result.as_dict()

    job = app.jobs.start("render", slug, work, RENDER_TIMEOUT_S)
    return {"ok": True, "job": job.view()}


@routes.post("/api/reel/agent")
def reel_agent(app: App, body: dict[str, Any]) -> dict[str, Any]:
    folder, _ = _load(app.root, body.get("slug"))
    agents.launch(app.root, str(body.get("agent", "claude")),
                  agents.prompt("revise", slug=folder.name, note=str(body.get("note", ""))))
    return {"ok": True}


@routes.post("/api/agent")
def new_with_agent(app: App, body: dict[str, Any]) -> dict[str, Any]:
    text = agents.prompt(str(body.get("task", "")), brief=str(body.get("brief", "")))
    agents.launch(app.root, str(body.get("agent", "claude")), text)
    return {"ok": True}


@routes.post("/api/reel/open")
def reel_open(app: App, body: dict[str, Any]) -> dict[str, Any]:
    folder, _ = _load(app.root, body.get("slug"))
    agents.open_path(folder / "out" if (folder / "out").is_dir() else folder)
    return {"ok": True}
