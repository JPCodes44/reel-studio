"""ffprobe results, remembered per file version, so the window can lint every reel on each refresh."""

from __future__ import annotations

import os
import threading

from ..media import MediaError, MediaInfo, probe

_cache: dict[str, tuple[int, int, MediaInfo]] = {}
_lock = threading.Lock()


def cached_probe(path: str) -> MediaInfo:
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
    return info
