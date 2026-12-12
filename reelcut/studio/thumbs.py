"""Small JPG thumbnails of media files for the Media page, cached in .cache/thumbs/ by file version."""

from __future__ import annotations

import hashlib
import subprocess
import threading
from collections.abc import Callable
from pathlib import Path

THUMB_TIMEOUT_S = 30
VIDEO = {".mp4", ".mov", ".mkv", ".webm", ".m4v", ".avi"}
IMAGE = {".png", ".jpg", ".jpeg", ".webp", ".gif", ".bmp"}
AUDIO = {".m4a", ".mp3", ".wav", ".aac", ".flac", ".ogg", ".opus"}


def kind_of(path: Path) -> str:
    ext = path.suffix.lower()
    return "video" if ext in VIDEO else "image" if ext in IMAGE else "audio" if ext in AUDIO else "other"


def thumb_path(root: Path, media: Path) -> Path:
    st = media.stat()
    key = f"{media.resolve()}|{st.st_mtime_ns}|{st.st_size}".encode()
    return root / ".cache/thumbs" / f"{hashlib.sha1(key).hexdigest()}.jpg"


def make_thumb(root: Path, media: Path, *, run: Callable[..., subprocess.CompletedProcess] = subprocess.run) -> Path | None:
    kind = kind_of(media)
    if kind not in ("video", "image") or not media.is_file():
        return None
    out = thumb_path(root, media)
    if out.is_file():
        return out
    out.parent.mkdir(parents=True, exist_ok=True)
    for seek in ((["-ss", "0.5"], []) if kind == "video" else ([],)):  # very short videos have no frame at 0.5 s
        try:
            r = run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-nostdin", "-y", *seek, "-i", str(media),
                     "-frames:v", "1", "-vf", "scale=200:-2", "-q:v", "4", str(out)],
                    capture_output=True, timeout=THUMB_TIMEOUT_S)
        except (OSError, subprocess.TimeoutExpired):
            return None
        if r.returncode == 0 and out.is_file():
            return out
    return None


SCRUB_TIMEOUT_S = 300
SCRUB_MAX_S = 900  # longer files are scrubbed as they are
_scrub_locks: dict[str, threading.Lock] = {}
_scrub_guard = threading.Lock()


def scrub_path(root: Path, media: Path) -> Path:
    st = media.stat()
    key = f"{media.resolve()}|{st.st_mtime_ns}|{st.st_size}".encode()
    return root / ".cache/scrub" / f"{hashlib.sha1(key).hexdigest()}.mp4"


def make_scrub(root: Path, media: Path, *, run: Callable[..., subprocess.CompletedProcess] = subprocess.run) -> Path | None:
    """A small silent copy of a video in which every frame is a keyframe, cached by file version.

    The timeline scrubs this copy while an edge or the playhead is dragged: a jump to any frame decodes one
    frame, where the file itself decodes everything since its last keyframe (often seconds of video)."""
    if kind_of(media) != "video" or not media.is_file():
        return None
    out = scrub_path(root, media)
    with _scrub_guard:
        lock = _scrub_locks.setdefault(out.name, threading.Lock())
    with lock:  # two requests for one file wait for one build
        if out.is_file():
            return out
        out.parent.mkdir(parents=True, exist_ok=True)
        tmp = out.with_suffix(".part.mp4")
        try:
            r = run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-nostdin", "-y", "-t", str(SCRUB_MAX_S), "-i", str(media),
                     "-an", "-vf", "scale=w=480:h=854:force_original_aspect_ratio=decrease:force_divisible_by=2",
                     "-c:v", "libx264", "-preset", "ultrafast", "-tune", "fastdecode", "-g", "1", "-crf", "27",
                     "-pix_fmt", "yuv420p", "-movflags", "+faststart", str(tmp)],
                    capture_output=True, timeout=SCRUB_TIMEOUT_S)
        except (OSError, subprocess.TimeoutExpired):
            tmp.unlink(missing_ok=True)
            return None
        if r.returncode != 0 or not tmp.is_file():
            tmp.unlink(missing_ok=True)
            return None
        tmp.replace(out)
        return out
