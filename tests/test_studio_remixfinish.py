"""remix-finish puts a remix back on the reel's clock: its cuts land on the reel's, at the reel's fps, length and sound."""

import subprocess

import numpy as np
import pytest

from reelcut.studio import remixfinish


def _clip(path, cuts, fps, length, audio=False):
    """A 90x160 clip that changes colour at each cut time."""
    colors = ["0x202020", "0xA0A0A0"]
    times = [0.0, *cuts, length]
    parts, inputs = [], []
    for i, (a, b) in enumerate(zip(times, times[1:])):
        inputs += ["-f", "lavfi", "-i", f"color=c={colors[i % len(colors)]}:s=90x160:r={fps}:d={b - a:.4f}"]
        parts.append(f"[{i}:v]")
    n = len(parts)
    cmd = ["ffmpeg", "-v", "error", "-y", *inputs]
    if audio:
        cmd += ["-f", "lavfi", "-i", f"sine=frequency=440:duration={length}"]
    cmd += ["-filter_complex", f"{''.join(parts)}concat=n={n}:v=1:a=0[v]", "-map", "[v]"]
    if audio:
        cmd += ["-map", f"{n}:a", "-c:a", "aac"]
    cmd += ["-c:v", "libx264", "-pix_fmt", "yuv420p", "-r", str(fps), str(path)]
    subprocess.run(cmd, check=True)


def _cuts(path):
    m = remixfinish._motion(path)
    return sorted(i / remixfinish.RATE for i in np.argsort(m)[-3:])


@pytest.mark.slow
def test_cuts_land_on_the_reels(tmp_path):
    reel, result, out = tmp_path / "reel.mp4", tmp_path / "result.mp4", tmp_path / "out.mp4"
    _clip(reel, [2.0, 5.0, 8.0], 30, 10.0, audio=True)
    _clip(result, [2.08, 5.12, 8.15], 24, 10.0)          # Genjutsu-style: 24 fps, drifting later
    anchors, before = remixfinish.find_anchors(reel, result)
    assert len(anchors) == 3 and before >= 100
    r = remixfinish.finish(reel, result, out, smooth=False)
    assert r.fps == 30 and abs(r.duration - 10.0) < 0.05 and r.drift_after_ms <= 40
    for got, want in zip(_cuts(out), [2.0, 5.0, 8.0]):
        assert abs(got - want) <= 0.04                     # within a frame at 30 fps
    streams = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "stream=codec_type", "-of", "csv=p=0", str(out)],
                             capture_output=True, text=True).stdout.split()
    assert streams == ["video", "audio"]                   # the reel's own sound


def test_mapper_is_linear_between_anchors():
    to_result = remixfinish._mapper([(2.1, 2.0), (5.2, 5.0)], reel_len=10.0, result_len=10.0)
    assert to_result(0) == 0 and abs(to_result(2.0) - 2.1) < 1e-9 and abs(to_result(5.0) - 5.2) < 1e-9
    assert abs(to_result(3.5) - 3.65) < 1e-9 and abs(to_result(10.0) - 10.0) < 1e-9
