"""Audio waveform of a media file for the timeline: loudest sample per slice, cached in .cache/peaks/ by file version."""

from __future__ import annotations

import hashlib
import json
import subprocess
from pathlib import Path
from typing import Any

import numpy as np

from .workspace import atomic_write

PEAKS_TIMEOUT_S = 120
SAMPLE_RATE = 8000
RATE = 50  # peaks per second of sound


def peaks_path(root: Path, media: Path) -> Path:
    st = media.stat()
    key = f"{media.resolve()}|{st.st_mtime_ns}|{st.st_size}".encode()
    return root / ".cache/peaks" / f"{hashlib.sha1(key).hexdigest()}.json"


def levels(raw: bytes) -> list[int]:
    """Mono 16-bit samples at SAMPLE_RATE to 0..100 per slice. The square root keeps quiet speech visible."""
    per = SAMPLE_RATE // RATE
    samples = np.frombuffer(raw[: len(raw) // 2 * 2], dtype="<i2")
    n = len(samples) // per
    if n == 0:
        return []
    top = np.abs(samples[: n * per].astype(np.int32)).reshape(n, per).max(axis=1)
    return np.round(np.sqrt(np.minimum(top, 32767) / 32767) * 100).astype(int).tolist()


def make_peaks(root: Path, media: Path) -> dict[str, Any]:
    """{"rate": peaks per second, "peaks": [0..100, ...]}; no peaks for a file without sound."""
    out = peaks_path(root, media)
    if out.is_file():
        try:
            return json.loads(out.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            pass  # a broken cache file is made again
    try:
        r = subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-nostdin", "-i", str(media), "-vn",
                            "-ac", "1", "-ar", str(SAMPLE_RATE), "-f", "s16le", "-"],
                           capture_output=True, timeout=PEAKS_TIMEOUT_S)
        found = levels(r.stdout) if r.returncode == 0 else []
    except (OSError, subprocess.TimeoutExpired):
        return {"rate": RATE, "peaks": []}  # not cached: the next look tries again
    data = {"rate": RATE, "peaks": found}
    try:
        atomic_write(out, json.dumps(data, separators=(",", ":")))
    except OSError:
        pass
    return data
