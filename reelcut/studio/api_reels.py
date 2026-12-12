"""Reels page API: the list, one reel's detail, small edits, renders and the agent buttons."""

from __future__ import annotations

import json
import re
import shutil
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
from .spec import MIN_SECONDS, ReelSpec, SpecClip, caption_text, load_spec, revisions, save_spec, skeleton
from .thumbs import kind_of
from .workspace import check_slug, media_dir, media_path, media_rel, reel_dir, slugs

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


def clips_changed(folder: Path, spec: ReelSpec, video: Path) -> bool:
    """Whether the timeline is no longer the one the video on disk was rendered from: the spec as it was at
    render time (the current one, or the revision last written before the video) has other clips. A caption or
    text edit alone doesn't count, so a finished render stays on screen through those."""
    try:
        made = video.stat().st_mtime
        if (folder / "spec.json").stat().st_mtime <= made:
            return False
        older = [(p.stat().st_mtime, p) for p in revisions(folder)]
        before = [x for x in older if x[0] <= made]
        then = load_spec(max(before)[1] if before else min(older)[1]) if older else None
    except (OSError, ValueError):
        return False
    return then is not None and then.clips != spec.clips


def _summary(root: Path, slug: str) -> tuple[dict[str, Any], ReelSpec | None, list[Issue]]:
    folder = reel_dir(root, slug)
    spec_path = folder / "spec.json"
    item: dict[str, Any] = {"slug": slug, "updated": spec_path.stat().st_mtime}
    try:
        spec = load_spec(spec_path)
    except (OSError, ValueError) as e:
        item.update(title=slug, platform="", status="broken", spec_error=str(e), errors=1, warnings=0,
                    poster=None, video=None, stale=False, outdated=False, is_draft=False, path=str(folder))
        return item, None, []
    issues = lint(spec, root, slug)
    reel, draft = folder / "out/reel.mp4", folder / "out/draft.mp4"
    fresh = reel.is_file() and reel.stat().st_mtime >= spec_path.stat().st_mtime
    shown = reel if reel.is_file() else draft
    item.update(
        title=spec.title, platform=spec.platform, status=reel_status(root, slug, issues, fresh),
        stale=reel.is_file() and not fresh,
        # The video shows other clips than the timeline holds now: the page plays the source files instead.
        outdated=shown.is_file() and clips_changed(folder, spec, shown),
        errors=sum(i.level == "error" for i in issues), warnings=sum(i.level == "warning" for i in issues),
        poster=file_url(root, folder / "out/poster.jpg"),
        video=file_url(root, reel) or file_url(root, draft), is_draft=not reel.is_file() and draft.is_file(),
        # What dragging the reel out of the window gives: the finished video, else the draft, else its folder.
        path=str(reel if reel.is_file() else draft if draft.is_file() else folder),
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


STILL_SECONDS = 3.0


def _index(value: object, size: int, what: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or not 0 <= value < size:
        raise ValueError(f"{what} {value!r} is out of range (the reel has {size} clip{'s' if size != 1 else ''})")
    return value


def _seconds(value: object, what: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or value != value or abs(value) == float("inf"):
        raise ValueError(f"{what} must be a number of seconds")
    return float(value)


def source_seconds(root: Path, file: str) -> float | None:
    """How long the clip's file runs, so a trim can't reach past its end. None for a photo or an unreadable file."""
    try:
        info = cached_probe(str(media_path(root, file)))
    except (MediaError, ValueError):
        return None
    return None if info.still else info.duration


def new_clip(root: Path, file: object) -> dict[str, Any]:
    """A fresh clip for a media file: the whole video, or 3 s of a photo. Trimming is the user's choice."""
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
    end = STILL_SECONDS if info.still else info.duration
    return {"file": media_rel(root, path), "start": 0.0, "end": round(end, 3)}


def project_clips(root: Path, file: str) -> list[dict[str, Any]]:
    """The clips of a Reelcut project (.reel) in the media folder, with their trims, as spec clips.
    Only the cut comes across: its texts, captions, music and look stay in the project."""
    path = media_path(root, file)
    if not path.is_file():
        raise ValueError(f"media/{file} doesn't exist")
    try:
        old = json.loads(path.read_text(encoding="utf-8"))
        listed = old["clips"]
        if not isinstance(listed, list):
            raise TypeError
    except (OSError, ValueError, KeyError, TypeError):
        raise ValueError(f"media/{file} isn't a Reelcut project that can be read") from None
    clips, skipped = [], 0
    for c in listed:
        try:
            src = (path.parent / str(c["path"])).resolve()
            rel = media_rel(root, src)  # refuses sources outside the media folder
            if not src.is_file() or not cached_probe(str(src)).has_video:
                raise ValueError
            clip = {"file": rel, "start": round(float(c.get("in", 0.0)), 3), "end": round(float(c["out"]), 3),
                    "speed": float(c.get("speed", 1.0)), "zoom": float(c.get("zoom", 1.0)),
                    "pan_x": float(c.get("panX", 0.0)), "pan_y": float(c.get("panY", 0.0)),
                    "motion": c.get("motion") or "none", "volume": 1.0 if c.get("audio", True) else 0.0}
            try:
                SpecClip.model_validate(clip)
            except ValueError:  # a setting this app doesn't have: keep the trim
                clip = {"file": rel, "start": clip["start"], "end": clip["end"]}
                SpecClip.model_validate(clip)
            clips.append(clip)
        except (KeyError, TypeError, ValueError, MediaError):
            skipped += 1
    if not clips:
        raise ValueError(f"media/{file} has no clips whose videos are in the media folder"
                         + (f" ({skipped} skipped)" if skipped else ""))
    return clips


def reel_media(root: Path, slug: object) -> str:
    """Another reel's video as a media file, for dropping that reel on the timeline: its finished render
    (else its draft) copied to reels/<slug>.mp4 in the media folder, since clips only come from there."""
    folder = reel_dir(root, check_slug(slug))
    src = next((p for p in (folder / "out/reel.mp4", folder / "out/draft.mp4") if p.is_file()), None)
    if src is None:
        raise ValueError(f"{slug} has no video yet: render it first")
    dst = media_dir(root) / "reels" / f"{folder.name}.mp4"
    same = dst.is_file() and (dst.stat().st_size, dst.stat().st_mtime_ns) == (src.stat().st_size, src.stat().st_mtime_ns)
    if not same:
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, dst)
    return media_rel(root, dst)


def clips_for(root: Path, file: object) -> list[dict[str, Any]]:
    """What dropping a media file adds: one clip, or every clip of a .reel project."""
    if isinstance(file, str) and file.lower().endswith(".reel"):
        return project_clips(root, file)
    return [new_clip(root, file)]


def edit_clips(root: Path, spec: ReelSpec, body: dict[str, Any]) -> ReelSpec:
    data = spec.model_dump(mode="json")
    clips: list[dict[str, Any]] = data["clips"]
    op = body.get("op")
    if op == "add":
        at = body.get("index")
        at = len(clips) if at is None else at
        if isinstance(at, bool) or not isinstance(at, int) or not 0 <= at <= len(clips):
            raise ValueError(f"index {at!r} is out of range (the reel has {len(clips)} clips)")
        reel = body.get("reel")
        clips[at:at] = clips_for(root, body.get("file") if reel is None else reel_media(root, reel))
    elif op == "move":
        src = _index(body.get("from"), len(clips), "from")
        dst = _index(body.get("to"), len(clips), "to")
        clips.insert(dst, clips.pop(src))
    elif op == "remove":
        del clips[_index(body.get("index"), len(clips), "index")]
    elif op == "trim":
        clip = clips[_index(body.get("index"), len(clips), "index")]
        start, end = _seconds(body.get("start", clip["start"]), "start"), _seconds(body.get("end", clip["end"]), "end")
        limit = source_seconds(root, clip["file"])
        clip["start"], clip["end"] = round(max(start, 0.0), 3), round(end if limit is None else min(end, limit), 3)
    elif op == "split":
        at = _index(body.get("index"), len(clips), "index")
        clip, cut = clips[at], round(_seconds(body.get("at"), "at"), 3)
        if not clip["start"] + MIN_SECONDS <= cut <= clip["end"] - MIN_SECONDS:
            raise ValueError("move the playhead further inside the clip to split it")
        # The transition into the next clip belongs to the second half; the two halves meet with a plain cut.
        clips[at:at + 1] = [{**clip, "end": cut, "transition": None}, {**clip, "start": cut}]
    else:
        raise ValueError(f"op must be add, move, remove, trim or split, not {op!r}")
    return ReelSpec.model_validate(data)


@routes.post("/api/reel/spec")
def reel_spec(app: App, body: dict[str, Any]) -> dict[str, Any]:
    """Replaces a reel's whole spec (what an agent does by writing spec.json), checked first; the old one
    is kept as a revision. With create, a reel that doesn't exist yet is made."""
    slug = check_slug(body.get("slug"))
    if not isinstance(body.get("spec"), dict):
        raise ValueError("spec must be the reel's spec as an object")
    new = ReelSpec.model_validate(body["spec"])
    with app.lock:
        folder = reel_dir(app.root, slug)
        if not (folder / "spec.json").is_file():
            if not body.get("create"):
                raise ValueError(f"there is no reel named {slug} (pass create to make it)")
            folder.mkdir(parents=True, exist_ok=True)
        save_spec(folder, new)
    return {"ok": True, "slug": slug, "issues": [i.as_dict() for i in lint(new, app.root, slug)]}


@routes.post("/api/reel/clips")
def reel_clips(app: App, body: dict[str, Any]) -> dict[str, Any]:
    with app.lock:
        folder, spec = _load(app.root, body.get("slug"))
        new = edit_clips(app.root, spec, body)
        save_spec(folder, new)
    return {"ok": True, "issues": [i.as_dict() for i in lint(new, app.root, folder.name)]}


@routes.post("/api/reel/music")
def reel_music(app: App, body: dict[str, Any]) -> dict[str, Any]:
    """Makes a sound from the media folder the reel's music, from its start and at the volume and ducking the
    reel already had; without file, takes the music off."""
    with app.lock:
        folder, spec = _load(app.root, body.get("slug"))
        music = None
        if body.get("file"):
            rel = str(body["file"])
            path = media_path(app.root, rel)
            if not path.is_file() or kind_of(path) != "audio":
                raise ValueError(f"media/{rel} is not a sound in the media folder")
            music = {**(spec.music.model_dump() if spec.music else {}), "file": media_rel(app.root, path), "start": 0.0}
        new = ReelSpec.model_validate({**spec.model_dump(), "music": music})
        save_spec(folder, new)
    return {"ok": True, "music": new.music.model_dump() if new.music else None,
            "issues": [i.as_dict() for i in lint(new, app.root, folder.name)]}


def slug_for(root: Path, file: str) -> str:
    """A free reel name made from a media file name: "My Clip (2).mp4" -> "my-clip-2"."""
    base = re.sub(r"[^a-z0-9]+", "-", Path(file).stem.lower()).strip("-")[:56].strip("-") or "reel"
    slug, n = base, 2
    while reel_dir(root, slug).exists():
        slug, n = f"{base}-{n}", n + 1
    return slug


@routes.post("/api/reel/new")
def reel_new(app: App, body: dict[str, Any]) -> dict[str, Any]:
    """Starts a reel from one media file (dropped on the page when no reel is open): the whole video,
    or the cut of a .reel project."""
    with app.lock:
        file = body.get("file")
        clips = clips_for(app.root, file)
        slug = slug_for(app.root, file if len(clips) > 1 or str(file).lower().endswith(".reel") else clips[0]["file"])
        spec = ReelSpec.model_validate({**skeleton(slug).model_dump(mode="json"), "clips": clips})
        folder = reel_dir(app.root, slug)
        folder.mkdir(parents=True)
        save_spec(folder, spec)
    return {"ok": True, "slug": slug}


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
