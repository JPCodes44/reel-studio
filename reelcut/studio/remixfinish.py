"""Finish a Genjutsu remix so it plays like the reel it copies.

Genjutsu hands back 24 fps footage whose cuts drift up to ~0.2 s from the reel's, while the reel is usually
30 fps. `finish` puts the result back on the reel's clock:

1. sync: finds the reel's cuts and motion beats, finds the same moments in the result, and maps the result's
   time onto the reel's piece by piece, so every beat lands where it did in the reel;
2. smooth: makes real in-between frames with RIFE (rife-ncnn-vulkan) instead of repeating frames, never
   blending across a cut;
3. puts out exactly the reel's frame rate and length, with the reel's own sound.

Run it on the Genjutsu result, and again (with smooth off) on an upscaled copy, whose timing an upscaler may move.
"""

from __future__ import annotations

import bisect
import json
import shutil
import subprocess
import tempfile
from dataclasses import dataclass
from pathlib import Path

import numpy as np

RATE = 120          # how finely the motion signals are sampled, frames a second
SUB = 5             # RIFE makes this many frames per source frame
SEARCH = 0.35       # how far (s) a beat may have drifted and still be matched
RIFE_MODEL = "rife-v4.6"


@dataclass
class Report:
    out: str
    fps: float
    frames: int
    duration: float
    anchors: list[tuple[float, float]]   # (result s, reel s)
    drift_before_ms: float               # the largest beat offset before syncing
    drift_after_ms: float                # and after
    smoothed: bool

    def json(self) -> str:
        return json.dumps(self.__dict__)


def _probe(path: Path) -> tuple[float, int, int, float]:
    out = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries",
                          "stream=r_frame_rate,width,height:format=duration", "-of", "json", str(path)],
                         capture_output=True, text=True, check=True).stdout
    d = json.loads(out)
    s = d["streams"][0]
    num, den = (int(x) for x in s["r_frame_rate"].split("/"))
    return num / den, int(s["width"]), int(s["height"]), float(d["format"]["duration"])


def _motion(path: Path) -> np.ndarray:
    """How much the picture changes from one 1/RATE s step to the next."""
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", str(path), "-vf", f"fps={RATE},scale=36:64,format=gray",
                          "-f", "rawvideo", "-"], capture_output=True, check=True).stdout
    f = np.frombuffer(raw, np.uint8).reshape(-1, 64, 36).astype(np.float32)
    return np.abs(np.diff(f, axis=0)).mean((1, 2))


def _smooth(m: np.ndarray) -> np.ndarray:
    """Spread each change over 1/24 s, so 24, 25 and 30 fps footage give comparable signals."""
    k = RATE // 24
    return np.convolve(m, np.ones(k) / k, mode="same")


def _peaks(m: np.ndarray, gap: float = 0.4) -> list[int]:
    """Cuts and the sharpest motion beats: maxima above 30 % of the biggest change, at least `gap` s apart."""
    floor = 0.3 * float(m.max())
    chosen: list[int] = []
    for i in np.argsort(m)[::-1]:
        if m[i] < floor:
            break
        if all(abs(int(i) - c) >= gap * RATE for c in chosen):
            chosen.append(int(i))
    return sorted(chosen)


def find_anchors(reel: Path, result: Path) -> tuple[list[tuple[float, float]], float]:
    """(result time, reel time) pairs for the beats found in both, plus the largest drift between them in ms."""
    a, b = _smooth(_motion(reel)), _smooth(_motion(result))
    reach = int(SEARCH * RATE)
    found: list[tuple[int, int]] = []           # (reel step, lag in steps)
    for p in _peaks(a):
        lo, hi = max(0, p - reach), min(len(b), p + reach + 1)
        if hi - lo < 3:
            continue
        q = lo + int(np.argmax(b[lo:hi]))
        if q in (lo, hi - 1) or b[q] < 0.5 * a[p]:   # at the edge, or nothing as strong: not the same beat
            continue
        found.append((p, q - p))
    # drift changes slowly: drop a beat whose lag disagrees with its neighbours'
    keep = [(p, k) for i, (p, k) in enumerate(found)
            if not (near := [kk for j, (_, kk) in enumerate(found) if j != i and abs(j - i) <= 2])
            or abs(k - float(np.median(near))) <= 0.15 * RATE]
    clean: list[tuple[float, float]] = []
    for p, k in keep:
        o, s = (p + k) / RATE, p / RATE
        if not clean or (o > clean[-1][0] + 0.05 and s > clean[-1][1] + 0.05):
            clean.append((o, s))
    drift = max((abs(o - s) for o, s in clean), default=0.0) * 1000
    return clean, drift


def _mapper(anchors: list[tuple[float, float]], reel_len: float, result_len: float):
    """Reel time -> result time, linear between anchors."""
    pts = [(0.0, 0.0), *anchors, (result_len, reel_len)]
    xs = [s for _, s in pts]
    ys = [o for o, _ in pts]

    def to_result(t: float) -> float:
        i = min(max(bisect.bisect_right(xs, t) - 1, 0), len(xs) - 2)
        x0, x1, y0, y1 = xs[i], xs[i + 1], ys[i], ys[i + 1]
        return y0 + (t - x0) * (y1 - y0) / (x1 - x0) if x1 > x0 else y0
    return to_result


def _cut_after(frames_dir: Path, n: int) -> set[int]:
    """Indexes i where frame i -> i+1 is a hard cut (RIFE must not blend these)."""
    small = []
    for i in range(1, n + 1):
        raw = subprocess.run(["ffmpeg", "-v", "error", "-i", str(frames_dir / f"{i:08d}.png"), "-vf",
                              "scale=36:64,format=gray", "-f", "rawvideo", "-"], capture_output=True, check=True).stdout
        small.append(np.frombuffer(raw, np.uint8).astype(np.float32))
    d = np.array([np.abs(small[i + 1] - small[i]).mean() for i in range(n - 1)])
    if not len(d):
        return set()
    floor = max(float(np.median(d)) * 6, 25.0)
    return {i for i, v in enumerate(d) if v > floor}


def finish(reel: Path, result: Path, out: Path, smooth: bool = True, keep_work: bool = False) -> Report:
    reel_fps, _, _, reel_len = _probe(reel)
    res_fps, w, h, res_len = _probe(result)
    anchors, before = find_anchors(reel, result)
    to_result = _mapper(anchors, reel_len, res_len)
    total = round(reel_len * reel_fps)
    rife = shutil.which("rife-ncnn-vulkan")
    if smooth and not rife:
        raise RuntimeError("rife-ncnn-vulkan is not installed (needed to smooth; pass smooth=False to skip)")
    work = Path(tempfile.mkdtemp(prefix="remix-finish-"))
    try:
        src = work / "in"
        src.mkdir()
        subprocess.run(["ffmpeg", "-v", "error", "-i", str(result), "-fps_mode", "passthrough", str(src / "%08d.png")], check=True)
        n = len(list(src.glob("*.png")))
        cuts = _cut_after(src, n) if smooth else set()
        if smooth:
            mid = work / "rife"
            mid.mkdir()
            subprocess.run([rife, "-i", str(src), "-o", str(mid), "-n", str(n * SUB), "-m",
                            str(Path(rife).resolve().parent / RIFE_MODEL), "-f", "%08d.png"],
                           check=True, capture_output=True)
        seq = work / "seq"
        seq.mkdir()
        for k in range(total):
            pos = to_result(k / reel_fps) * res_fps          # position in result frames (0-based)
            pos = min(max(pos, 0.0), n - 1)
            if smooth:
                step = round(pos * SUB) / SUB
                base = int(step)
                frac = step - base
                if frac and base in cuts:                     # between two shots: take the nearer real frame
                    pick = src / f"{(base + (1 if frac >= 0.5 else 0)) + 1:08d}.png"
                else:
                    pick = mid / f"{round(step * SUB) + 1:08d}.png"
            else:
                pick = src / f"{round(pos) + 1:08d}.png"
            (seq / f"{k:08d}.png").symlink_to(pick)
        out.parent.mkdir(parents=True, exist_ok=True)
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-framerate", f"{reel_fps}", "-i", str(seq / "%08d.png"),
                        "-i", str(reel), "-map", "0:v", "-map", "1:a?", "-c:v", "libx264", "-crf", "14",
                        "-preset", "slow", "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "192k",
                        "-t", f"{reel_len}", str(out)], check=True)
    finally:
        if not keep_work:
            shutil.rmtree(work, ignore_errors=True)
    # score the result on the beats it was synced on (a new, weaker match in the check is not a regression)
    synced = [s for _, s in anchors]
    check = [(o, s) for o, s in find_anchors(reel, out)[0] if any(abs(s - t) <= 0.05 for t in synced)]
    after = max((abs(o - s) for o, s in check), default=0.0) * 1000
    _, _, _, length = _probe(out)
    return Report(str(out), reel_fps, total, length, anchors, round(before), round(after), smooth)
