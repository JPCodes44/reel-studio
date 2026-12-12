"""Storyboards: a reel planned scene by scene (a text and its photos) before anything is generated.

Each lives in <workspace>/storyboards/<slug>/: board.json, images/ (the copies of the photos its scenes use) and
music/ (the copy of the one track that plays under the whole storyboard).
Also the library the page offers: every image under ~/Pictures and ~/Downloads, and every sound under ~/Videos,
~/Music and ~/Downloads, newest added first.
"""

from __future__ import annotations

import base64
import binascii
import hashlib
import io
import ipaddress
import json
import os
import re
import secrets
import shutil
import socket
import subprocess
import time
import urllib.request
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from PIL import Image

from . import skills as skill_files
from .thumbs import AUDIO, IMAGE
from .workspace import WorkspaceError, atomic_write, check_slug

MAX_SCENES = 200
MAX_IMAGES = 24  # per scene
MAX_TEXT = 20000
MAX_TITLE = 120
MAX_IMPORT = 25 << 20  # bytes of a picture dragged in from a web page
FETCH_TIMEOUT_S = 15
FORMATS = {"JPEG": ".jpg", "PNG": ".png", "WEBP": ".webp", "GIF": ".gif", "BMP": ".bmp"}  # kept as they are; others become PNG
SCENE_ID = re.compile(r"[a-z0-9]{1,16}")
IMAGE_NAME = re.compile(r"[0-9a-f]{16}\.[a-z0-9]{2,5}")
# The setup of the whole reel, written before any scene: what it is and why, then the world every scene shares.
SETUP_FIELDS = ("idea", "why", "audience", "hook", "ending", "where", "look", "tone", "avoid", "format")
MAX_CHARACTERS = 12
# What one scene holds besides what happens in it (its text) and its photos. A scene marked `ai` is left for the
# AI to imagine; with every scene marked, or none written, the whole reel is imagined from the setup alone.
SCENE_FIELDS = ("length", "camera", "who", "where", "says", "sound", "onscreen")
# The reel this one takes its format from: a link an agent watches before making anything. `url` is what to watch
# (a video file or a page), `page` and `original` where it came from, `poster` a still of it.
REFERENCE_FIELDS = ("url", "title", "by", "poster", "page", "original")
MAX_URL = 2000
REFS = "refs"  # the slot id of the setup's own reference photos (the place, the look)
# The Remix page: the reference reel remade with Higgsfield Genjutsu. Its photos are the characters and objects to put in.
REMIX = "remix"  # the slot id of the remix's photos
REMIX_FIELDS = ("part", "who", "background", "lighting", "voice", "style", "keep", "avoid")
REMIX_MODES = ("motion", "swap", "style")  # copy the motion onto my character; swap someone or something in the reel; redraw it in a look
# What happens to Genjutsu's result: put back on the reel's clock and smoothed (free, `reelcut remix-finish`),
# that and upscaled with Topaz on Higgsfield (paid), or left as it came.
REMIX_FINISHES = ("smooth", "upscale", "none")
SIZES = ("480p", "720p", "1080p", "4k")  # what the reel is made at, for a storyboard and for a remix; not every model has every one
SOURCES = ("pictures", "downloads", "music", "videos")
KINDS: dict[str, tuple[set[str], tuple[str, ...]]] = {  # what the library offers: extensions, and the folders searched
    "image": (IMAGE, ("pictures", "downloads")),
    "audio": (AUDIO, ("videos", "music", "downloads")),
}


def base(root: Path) -> Path:
    return root / "storyboards"


def board_dir(root: Path, slug: str) -> Path:
    return base(root) / check_slug(slug)


def _file(root: Path, slug: str) -> Path:
    return board_dir(root, slug) / "board.json"


def new_scene() -> dict[str, Any]:
    return {"id": secrets.token_hex(4), "text": "", **{k: "" for k in SCENE_FIELDS}, "ai": False, "images": []}


def empty_setup() -> dict[str, Any]:
    return {**{k: "" for k in SETUP_FIELDS}, "resolution": "720p", "reference": None, "images": [], "characters": []}


def empty_remix() -> dict[str, Any]:
    return {"mode": REMIX_MODES[0], "resolution": "720p", "finish": REMIX_FINISHES[0], **{k: "" for k in REMIX_FIELDS}, "images": []}


def _read_remix(data: object) -> dict[str, Any]:
    r = data if isinstance(data, dict) else {}
    out = empty_remix()
    if r.get("mode") in REMIX_MODES:
        out["mode"] = r["mode"]
    if r.get("resolution") in SIZES:
        out["resolution"] = r["resolution"]
    if r.get("finish") in REMIX_FINISHES:
        out["finish"] = r["finish"]
    out.update({k: str(r.get(k, "")) for k in REMIX_FIELDS})
    out["images"] = [str(i) for i in r.get("images", []) if isinstance(i, str)] if isinstance(r.get("images", []), list) else []
    return out


def _link(value: object) -> bool:
    if not isinstance(value, str) or len(value) > MAX_URL or any(c.isspace() or ord(c) < 32 for c in value):
        return False
    try:
        parts = urlsplit(value)
    except ValueError:
        return False
    return parts.scheme in ("http", "https") and bool(parts.hostname)


def _read_reference(data: object) -> dict[str, str] | None:
    if not (isinstance(data, dict) and _link(data.get("url"))):
        return None
    return {k: str(data.get(k, "")) for k in REFERENCE_FIELDS}


def _check_reference(data: object) -> dict[str, str] | None:
    if data is None:
        return None
    if not isinstance(data, dict) or not _link(data.get("url")):
        raise WorkspaceError("the reference reel needs a link that starts with http:// or https://")
    out = {"url": data["url"]}
    for k in ("title", "by"):
        out[k] = " ".join(_check_text(data.get(k, ""), f"the reference reel's {k}", MAX_TITLE * 4).split())[:MAX_TITLE]
    for k in ("poster", "page", "original"):
        v = data.get(k, "")
        if v != "" and not _link(v):
            raise WorkspaceError(f"the reference reel's {k} must be a link or empty")
        out[k] = v
    return {k: out[k] for k in REFERENCE_FIELDS}


def _read_setup(data: object) -> dict[str, Any]:
    s = data if isinstance(data, dict) else {}
    out = empty_setup()
    out.update({k: str(s.get(k, "")) for k in SETUP_FIELDS})
    if s.get("resolution") in SIZES:
        out["resolution"] = s["resolution"]
    out["reference"] = _read_reference(s.get("reference"))
    out["images"] = [str(i) for i in s.get("images", [])]
    out["characters"] = [{"id": str(c["id"]), "name": str(c.get("name", "")), "text": str(c.get("text", "")),
                          "images": [str(i) for i in c.get("images", [])]} for c in s.get("characters", [])]
    return out


def _slot(board: dict[str, Any], slot_id: object) -> dict[str, Any] | None:
    """What holds photos: a scene, a character, or the setup itself (its id is "refs")."""
    if slot_id == REFS:
        return board["setup"]
    if slot_id == REMIX:
        return board["remix"]
    return next((s for s in [*board["scenes"], *board["setup"]["characters"]] if s["id"] == slot_id), None)


def _all_images(board: dict[str, Any]) -> set[str]:
    setup = board["setup"]
    return {i for s in [*board["scenes"], *setup["characters"], setup, board["remix"]] for i in s["images"]}


def _clean_title(title: object) -> str:
    if not isinstance(title, str) or not title.strip():
        raise WorkspaceError("a storyboard needs a title")
    return " ".join(title.split())[:MAX_TITLE]


def load(root: Path, slug: str) -> dict[str, Any]:
    path = _file(root, slug)
    if not path.is_file():
        raise WorkspaceError(f"there is no storyboard {slug!r}")
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        scenes = [{"id": str(s["id"]), "text": str(s.get("text", "")), **{k: str(s.get(k, "")) for k in SCENE_FIELDS},
                   "ai": s.get("ai") is True, "images": [str(i) for i in s.get("images", [])]} for s in data["scenes"]]
        music = data.get("music")
        if not (isinstance(music, dict) and isinstance(music.get("file"), str) and IMAGE_NAME.fullmatch(music["file"])):
            music = None
        return {"title": str(data["title"]), "setup": _read_setup(data.get("setup")), "scenes": scenes,
                "skills": [str(n) for n in data.get("skills", []) if isinstance(n, str)],
                "remix": _read_remix(data.get("remix")),
                "music": {"file": music["file"], "name": str(music.get("name") or music["file"]),
                          **_read_trim(music)} if music else None}
    except (ValueError, KeyError, TypeError, AttributeError) as e:
        raise WorkspaceError(f"storyboard {slug!r} has a broken board.json: {e}") from e


def _read_trim(music: dict[str, Any]) -> dict[str, Any]:
    """The part of the track to use, in seconds: start, and end (None for "to the end of the track")."""
    def num(v: object) -> float | None:
        return round(float(v), 2) if isinstance(v, (int, float)) and not isinstance(v, bool) and 0 <= v < 86400 else None
    start, end = num(music.get("start")) or 0.0, num(music.get("end"))
    return {"start": start, "end": end if end is not None and end > start else None}


def _write(root: Path, slug: str, board: dict[str, Any]) -> None:
    atomic_write(_file(root, slug), json.dumps(board, indent=2, ensure_ascii=False) + "\n")


def listing(root: Path) -> list[dict[str, Any]]:
    out = []
    if not base(root).is_dir():
        return out
    for d in base(root).iterdir():
        try:
            board = load(root, d.name)
        except WorkspaceError:
            continue  # not a storyboard, or one whose file a hand edit broke
        first = next((i for s in [*board["scenes"], *board["setup"]["characters"], board["setup"], board["remix"]] for i in s["images"]), None)
        out.append({"slug": d.name, "title": board["title"], "scenes": len(board["scenes"]),
                    "modified": (d / "board.json").stat().st_mtime, "image": first})
    return sorted(out, key=lambda b: b["modified"], reverse=True)


def create(root: Path, title: object) -> str:
    title = _clean_title(title)
    stem = re.sub(r"[^a-z0-9]+", "-", title.lower()).strip("-")[:48].strip("-") or "storyboard"
    slug, n = stem, 2
    while board_dir(root, slug).exists():
        slug, n = f"{stem}-{n}", n + 1
    _write(root, slug, {"title": title, "setup": empty_setup(), "scenes": [new_scene()], "music": None, "remix": empty_remix()})
    return slug


def _check_images(folder: Path, imgs: object, what: str) -> list[str]:
    if not isinstance(imgs, list) or len(imgs) > MAX_IMAGES:
        raise WorkspaceError(f"{what} can hold at most {MAX_IMAGES} photos")
    for name in imgs:
        if not isinstance(name, str) or not IMAGE_NAME.fullmatch(name) or not (folder / name).is_file():
            raise WorkspaceError(f"{what}: {name!r} is not a photo of this storyboard")
    return list(dict.fromkeys(imgs))


def _check_flag(value: object, what: str) -> bool:
    if not isinstance(value, bool):
        raise WorkspaceError(f"{what} must be true or false")
    return value


def _check_text(value: object, what: str, limit: int = MAX_TEXT) -> str:
    if not isinstance(value, str) or len(value) > limit:
        raise WorkspaceError(f"{what} must be text of at most {limit} characters")
    return value


def _check_setup(root: Path, slug: str, setup: object, taken: set[str]) -> dict[str, Any]:
    if not isinstance(setup, dict):
        raise WorkspaceError("setup must be an object")
    images = board_dir(root, slug) / "images"
    out: dict[str, Any] = {k: _check_text(setup.get(k, ""), f"setup {k}") for k in SETUP_FIELDS}
    out["resolution"] = setup.get("resolution", "720p")
    if out["resolution"] not in SIZES:
        raise WorkspaceError(f"setup resolution must be one of {', '.join(SIZES)}")
    out["reference"] = _check_reference(setup.get("reference"))
    out["images"] = _check_images(images, setup.get("images", []), "the setup")
    people = setup.get("characters", [])
    if not isinstance(people, list) or len(people) > MAX_CHARACTERS:
        raise WorkspaceError(f"characters must be a list of at most {MAX_CHARACTERS}")
    out["characters"], seen = [], set(taken)
    for n, c in enumerate(people, 1):
        if not isinstance(c, dict):
            raise WorkspaceError(f"character {n} must be an object")
        cid = c.get("id")
        if not isinstance(cid, str) or not SCENE_ID.fullmatch(cid) or cid in seen or cid in (REFS, REMIX):
            raise WorkspaceError(f"character {n} has a bad or repeated id")
        seen.add(cid)
        out["characters"].append({"id": cid, "name": _check_text(c.get("name", ""), f"character {n}: the name", MAX_TITLE),
                                  "text": _check_text(c.get("text", ""), f"character {n}: the description"),
                                  "images": _check_images(images, c.get("images", []), f"character {n}")})
    return out


def _check_remix(root: Path, slug: str, remix: object) -> dict[str, Any]:
    if not isinstance(remix, dict):
        raise WorkspaceError("remix must be an object")
    mode, size = remix.get("mode", REMIX_MODES[0]), remix.get("resolution", "720p")
    if mode not in REMIX_MODES:
        raise WorkspaceError(f"remix mode must be one of {', '.join(REMIX_MODES)}")
    if size not in SIZES:
        raise WorkspaceError(f"remix resolution must be one of {', '.join(SIZES)}")
    finish = remix.get("finish", REMIX_FINISHES[0])
    if finish not in REMIX_FINISHES:
        raise WorkspaceError(f"remix finish must be one of {', '.join(REMIX_FINISHES)}")
    return {"mode": mode, "resolution": size, "finish": finish, **{k: _check_text(remix.get(k, ""), f"remix {k}") for k in REMIX_FIELDS},
            "images": _check_images(board_dir(root, slug) / "images", remix.get("images", []), "the remix")}


def _check_scenes(root: Path, slug: str, scenes: object) -> list[dict[str, Any]]:
    if not isinstance(scenes, list) or len(scenes) > MAX_SCENES:
        raise WorkspaceError(f"scenes must be a list of at most {MAX_SCENES}")
    out, seen = [], {REFS, REMIX}
    images = board_dir(root, slug) / "images"
    for n, s in enumerate(scenes, 1):
        if not isinstance(s, dict):
            raise WorkspaceError(f"scene {n} must be an object")
        sid, text, imgs = s.get("id"), s.get("text", ""), s.get("images", [])
        if not isinstance(sid, str) or not SCENE_ID.fullmatch(sid) or sid in seen:
            raise WorkspaceError(f"scene {n} has a bad or repeated id")
        seen.add(sid)
        out.append({"id": sid, "text": _check_text(text, f"scene {n}: the text"),
                    **{k: _check_text(s.get(k, ""), f"scene {n}: {k}") for k in SCENE_FIELDS},
                    "ai": _check_flag(s.get("ai", False), f"scene {n}: ai"),
                    "images": _check_images(images, imgs, f"scene {n}")})
    return out


def save(root: Path, slug: str, title: object, scenes: object, setup: object = None, skills: object = None,
         remix: object = None) -> dict[str, Any]:
    """Replaces the title, the scenes and (when given) the setup, the style skills and the remix. The music is set on its own."""
    old = load(root, slug)  # it must exist
    checked = _check_scenes(root, slug, scenes)
    board = {"title": _clean_title(title), "scenes": checked, "music": old["music"],
             "skills": old["skills"] if skills is None else skill_files.check(root, skills),
             "remix": old["remix"] if remix is None else _check_remix(root, slug, remix),
             "setup": old["setup"] if setup is None else _check_setup(root, slug, setup, {s["id"] for s in checked})}
    board = {k: board[k] for k in ("title", "setup", "skills", "scenes", "music", "remix")}
    if setup is None and {c["id"] for c in board["setup"]["characters"]} & {s["id"] for s in checked}:
        raise WorkspaceError("a scene has the id of a character")
    _write(root, slug, board)
    used = _all_images(board)
    images = board_dir(root, slug) / "images"
    if images.is_dir():
        for p in images.iterdir():  # copies nothing uses any more
            if p.is_file() and p.name not in used:
                p.unlink(missing_ok=True)
    return board


def attach(root: Path, slug: str, slot_id: object, source: object, rel: object) -> tuple[dict[str, Any], str]:
    """Copies a library image into the storyboard and adds it to a scene, a character or the setup ("refs").

    Returns the board and the copy's name.
    """
    src = library_path(source, rel)
    return _attach(root, slug, slot_id, src.read_bytes(), src.suffix.lower())


def attach_bytes(root: Path, slug: str, slot_id: object, data: bytes) -> tuple[dict[str, Any], str]:
    """Adds a picture that came as bytes (dragged in from a web page) to a scene, a character or the setup."""
    data, ext = _as_image(data)
    return _attach(root, slug, slot_id, data, ext)


def _attach(root: Path, slug: str, slot_id: object, data: bytes, ext: str) -> tuple[dict[str, Any], str]:
    board = load(root, slug)
    scene = _slot(board, slot_id)
    if scene is None:
        raise WorkspaceError("that scene or character is not saved yet")
    name = hashlib.sha1(data).hexdigest()[:16] + ext
    if name not in scene["images"]:
        if len(scene["images"]) >= MAX_IMAGES:
            raise WorkspaceError(f"a scene can hold at most {MAX_IMAGES} photos")
        dest = board_dir(root, slug) / "images" / name
        if not dest.is_file():
            dest.parent.mkdir(parents=True, exist_ok=True)
            tmp = dest.with_name(f".{name}.tmp")
            tmp.write_bytes(data)
            os.replace(tmp, dest)
        scene["images"].append(name)
        _write(root, slug, board)
    return board, name


# ---- pictures dragged in from a web page ----

def _as_image(data: bytes) -> tuple[bytes, str]:
    """The bytes and their extension, once they are known to be a picture. Unusual formats (AVIF, TIFF) become PNG."""
    try:
        with Image.open(io.BytesIO(data)) as im:
            fmt = im.format or ""
            if fmt in FORMATS:
                im.verify()
                return data, FORMATS[fmt]
            out = io.BytesIO()
            im.convert("RGBA" if im.mode in ("RGBA", "LA", "P") else "RGB").save(out, "PNG")
            return out.getvalue(), ".png"
    except Exception as e:  # noqa: BLE001 - Pillow raises many kinds for a file that is not a picture
        raise WorkspaceError("that is not a picture") from e


def _check_public(url: str) -> None:
    """Only the open web: a page must not be able to make this server read the machine's own or the home network's addresses."""
    parts = urlsplit(url)
    if parts.scheme not in ("http", "https") or not parts.hostname:
        raise WorkspaceError("only http and https pictures can be fetched")
    try:
        found = socket.getaddrinfo(parts.hostname, parts.port or (443 if parts.scheme == "https" else 80), type=socket.SOCK_STREAM)
    except OSError as e:
        raise WorkspaceError(f"can't find {parts.hostname}") from e
    for info in found:
        if not ipaddress.ip_address(info[4][0]).is_global:
            raise WorkspaceError(f"{parts.hostname} is not on the public web")


class _CheckedRedirects(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):  # noqa: ANN001 - urllib's signature
        _check_public(newurl)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def _download(url: str) -> bytes:
    _check_public(url)
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (X11; Linux x86_64) Chrome/130 Safari/537.36",
                                               "Accept": "image/*,*/*;q=0.5"})
    with urllib.request.build_opener(_CheckedRedirects).open(req, timeout=FETCH_TIMEOUT_S) as r:
        data = r.read(MAX_IMPORT + 1)
    if len(data) > MAX_IMPORT:
        raise WorkspaceError("that picture is larger than 25 MB")
    return data


def fetch_image(sources: object) -> bytes:
    """The first of the sources that gives a picture. A source is an http(s) address or a data: URL."""
    if not isinstance(sources, list) or not sources or len(sources) > 6 or not all(isinstance(s, str) for s in sources):
        raise WorkspaceError("sources must be a short list of picture addresses")
    problems = []
    for src in sources:
        try:
            if src.startswith("data:"):
                head, _, body = src.partition(",")
                if not head.startswith("data:image/") or not head.endswith(";base64"):
                    raise WorkspaceError("not a picture")
                data = base64.b64decode(body, validate=False)
            else:
                data = _download(src)
            _as_image(data)
            return data
        except (WorkspaceError, OSError, ValueError, binascii.Error) as e:
            problems.append(str(e))
    raise WorkspaceError("couldn't get that picture: " + "; ".join(dict.fromkeys(problems)))


def image_path(root: Path, slug: str, name: object) -> Path:
    if not isinstance(name, str) or not IMAGE_NAME.fullmatch(name):
        raise WorkspaceError("bad photo name")
    path = board_dir(root, slug) / "images" / name
    if not path.is_file():
        raise WorkspaceError("this storyboard has no such photo")
    return path


def set_music(root: Path, slug: str, source: object, rel: object) -> dict[str, Any]:
    """Copies a library sound into the storyboard as its music, in place of any it had."""
    board = load(root, slug)
    src = library_path(source, rel, "audio")
    with src.open("rb") as f:
        name = hashlib.file_digest(f, "sha1").hexdigest()[:16] + src.suffix.lower()
    folder = board_dir(root, slug) / "music"
    folder.mkdir(parents=True, exist_ok=True)
    if not (folder / name).is_file():
        tmp = folder / f".{name}.tmp"
        shutil.copyfile(src, tmp)
        os.replace(tmp, folder / name)
    board["music"] = {"file": name, "name": src.name, "start": 0.0, "end": None}
    _write(root, slug, board)
    for p in folder.iterdir():
        if p.is_file() and p.name != name:
            p.unlink(missing_ok=True)
    return board


def trim_music(root: Path, slug: str, start: object, end: object) -> dict[str, Any]:
    """Keeps only start..end seconds of the music for the reel (end None: to the end). The file is left whole."""
    board = load(root, slug)
    if not board["music"]:
        raise WorkspaceError("this storyboard has no music")
    for v in (start, end):
        if v is not None and (isinstance(v, bool) or not isinstance(v, (int, float)) or not 0 <= v < 86400):
            raise WorkspaceError("start and end are seconds into the track")
    start = round(float(start or 0), 2)
    end = None if end is None else round(float(end), 2)
    if end is not None and end - start < 1:
        raise WorkspaceError("keep at least one second of the track")
    board["music"] = {**board["music"], "start": start, "end": end}
    _write(root, slug, board)
    return board


def clear_music(root: Path, slug: str) -> dict[str, Any]:
    board = load(root, slug)
    board["music"] = None
    _write(root, slug, board)
    shutil.rmtree(board_dir(root, slug) / "music", ignore_errors=True)
    return board


def music_path(root: Path, slug: str) -> Path:
    music = load(root, slug)["music"]
    path = board_dir(root, slug) / "music" / music["file"] if music else None
    if path is None or not path.is_file():
        raise WorkspaceError("this storyboard has no music")
    return path


def delete(root: Path, slug: str) -> Path:
    """Moves the storyboard to <workspace>/.trash/storyboards/, where a mistake can be taken back."""
    load(root, slug)
    dest = root / ".trash/storyboards" / f"{slug}-{time.strftime('%Y%m%d-%H%M%S')}"
    dest.parent.mkdir(parents=True, exist_ok=True)
    while dest.exists():
        dest = dest.with_name(dest.name + "x")
    os.replace(board_dir(root, slug), dest)
    return dest


# ---- the image library ----

def library_dirs() -> dict[str, Path]:
    return {"pictures": (Path.home() / "Pictures").resolve(), "downloads": (Path.home() / "Downloads").resolve(),
            "music": (Path.home() / "Music").resolve(), "videos": (Path.home() / "Videos").resolve()}


def library_path(source: object, rel: object, kind: str = "image") -> Path:
    dirs = library_dirs()
    exts, sources = KINDS[kind]
    if source not in sources:
        raise WorkspaceError(f"source must be one of {', '.join(sources)}")
    if not isinstance(rel, str) or not rel.strip():
        raise WorkspaceError("image file name is empty")
    target = (dirs[source] / rel).resolve()
    if dirs[source] not in target.parents or target.suffix.lower() not in exts or not target.is_file():
        raise WorkspaceError(f"{rel!r} is not {'an image' if kind == 'image' else 'a sound'} in {source}")
    return target


def _born(paths: list[Path]) -> list[float]:
    """When each file arrived on this disk: its birth time, which a rename keeps and a copy sets. 0 where unknown."""
    out: list[float] = []
    for i in range(0, len(paths), 400):
        chunk = paths[i:i + 400]
        try:
            r = subprocess.run(["stat", "-c", "%W", "--", *map(str, chunk)], capture_output=True, text=True, timeout=20)
            got = [float(x) for x in r.stdout.split()]
        except (OSError, ValueError, subprocess.TimeoutExpired):
            got = []
        out += got if len(got) == len(chunk) else [0.0] * len(chunk)
    return out


def library(source: str = "", kind: str = "image") -> list[dict[str, Any]]:
    """Every image under ~/Pictures and ~/Downloads, or sound under ~/Videos, ~/Music and ~/Downloads, newest added first."""
    exts, sources = KINDS[kind]
    found: dict[Path, tuple[str, str]] = {}  # by real path: Pictures may hold a link to Downloads
    for name, folder in library_dirs().items():
        if name not in sources or source not in ("", name) or not folder.is_dir():
            continue
        for dirpath, dirnames, filenames in os.walk(folder, followlinks=True):
            dirnames[:] = [d for d in dirnames if not d.startswith(".")]
            if len(Path(dirpath).relative_to(folder).parts) > 8:
                dirnames[:] = []
            for fn in filenames:
                p = Path(dirpath) / fn
                if fn.startswith(".") or p.suffix.lower() not in exts:
                    continue
                real = p.resolve()
                if folder in real.parents and real.is_file():
                    found.setdefault(real, (name, p.relative_to(folder).as_posix()))
    paths = list(found)
    items = []
    for p, born in zip(paths, _born(paths)):
        src, rel = found[p]
        st = p.stat()
        items.append({"source": src, "rel": rel, "name": p.name, "added": born or st.st_mtime, "size": st.st_size})
    return sorted(items, key=lambda i: (-i["added"], i["rel"]))
