"""ffprobe results, remembered per file version, so the window can lint every reel on each refresh.

The window also keeps them on disk (persist()), so a big media folder is listed at once after a restart
instead of being probed file by file again."""

from __future__ import annotations

import atexit
import dataclasses
import json
import os
import threading
import time
from pathlib import Path

from ..media import MediaError, MediaInfo, probe

SAVE_EVERY_S = 3.0
_cache: dict[str, tuple[int, int, MediaInfo]] = {}
_lock = threading.Lock()
_file: Path | None = None
_dirty = False
_saved_at = 0.0


def persist(file: Path) -> None:
    """Keep the cache in this file from now on, and read what an earlier run left there."""
    global _file
    try:
        raw = json.loads(file.read_text(encoding="utf-8"))
        loaded = {path: (int(m), int(s), MediaInfo(**info)) for path, (m, s, info) in raw.items()}
    except (OSError, ValueError, TypeError):
        loaded = {}  # missing, damaged or from another version: probe again
    with _lock:
        if _file is None:
            atexit.register(save)
        _file = file
        for path, hit in loaded.items():
            _cache.setdefault(path, hit)


def save() -> None:
    global _dirty, _saved_at
    with _lock:
        if _file is None or not _dirty:
            return
        file, _dirty, _saved_at = _file, False, time.monotonic()
        data = {path: (m, s, dataclasses.asdict(info)) for path, (m, s, info) in _cache.items()}
    try:
        file.parent.mkdir(parents=True, exist_ok=True)
        tmp = file.with_suffix(f".{os.getpid()}.tmp")
        tmp.write_text(json.dumps(data), encoding="utf-8")
        os.replace(tmp, file)
    except OSError:
        pass  # a cache: the next run probes again


def cached_probe(path: str) -> MediaInfo:
    global _dirty
    try:
        st = os.stat(path)
    except OSError:
        raise MediaError(f"{path} is missing") from None
    with _lock:
        hit = _cache.get(path)
        if hit and hit[0] == st.st_mtime_ns and hit[1] == st.st_size:
            return hit[2]
    info = probe(path)  # ffprobe has its own 30 s timeout
    with _lock:
        _cache[path] = (st.st_mtime_ns, st.st_size, info)
        _dirty = True
        due = _file is not None and time.monotonic() - _saved_at > SAVE_EVERY_S
    if due:
        save()
    return info
