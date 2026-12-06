"""The Python export must look and sound like the C++ one for the same project."""

import json
import os
import subprocess

import pytest

from reelcut.core.importer import convert_old
from reelcut.export import export
from reelcut.media import probe

CPP = "/home/jp/reelcut/build/reelcut"


def _ffmpeg(args, what):
    run = subprocess.run(["ffmpeg", "-hide_banner", "-nostats", *args], capture_output=True, text=True, timeout=300)
    assert run.returncode == 0, f"ffmpeg failed for {what}:\n{run.stderr[-1500:]}"
    return run.stderr


def ssim(a, b) -> float:
    err = _ffmpeg(["-i", a, "-i", b, "-lavfi", "[0:v][1:v]ssim", "-f", "null", "-"], "whole-video ssim")
    return float(err.rsplit("All:", 1)[1].split()[0])


def min_frame_ssim(a, b, stats) -> float:
    _ffmpeg(["-i", a, "-i", b, "-lavfi", f"[0:v][1:v]ssim=stats_file={stats}", "-f", "null", "-"], "per-frame ssim")
    values = [float(line.split("All:")[1].split()[0]) for line in open(stats) if "All:" in line]
    assert values, "no per-frame ssim lines"
    return min(values)


def crop_ssim(a, b, t, box) -> float:
    """SSIM of one frame at time t, over box = (x, y, w, h) in output pixels."""
    x, y, w, h = box
    crop = f"crop={w}:{h}:{x}:{y}"
    err = _ffmpeg(["-ss", str(t), "-i", a, "-ss", str(t), "-i", b, "-filter_complex",
                   f"[0:v]{crop}[a];[1:v]{crop}[b];[a][b]ssim", "-frames:v", "1", "-f", "null", "-"], f"crop ssim at {t}")
    return float(err.rsplit("All:", 1)[1].split()[0])


def loudness(path) -> float:
    err = _ffmpeg(["-i", path, "-af", "ebur128", "-f", "null", "-"], "loudness")
    return float(err[err.rindex("Summary:"):].split("I:")[1].split("LUFS")[0])


# Where each component sits on the 1080x1920 frame, and a moment it is on screen.
MOMENTS = {
    "transition": (2.25, (0, 0, 1080, 1920)),        # inside the iris, 2.0 to 2.5 s
    "text overlay": (1.0, (0, 250, 1080, 270)),      # "Parity check" band around y = 0.2
    "captions": (0.5, (320, 1250, 340, 120)),        # the words "one two"
    "layer": (1.0, (594, 96, 432, 768)),             # scale 0.4 at x = 0.75, y = 0.25
    "vignette": (2.9, (0, 1520, 360, 400)),          # bottom-left corner, bare video, 1.0 to 3.0 s
}


def old_project(media) -> dict:
    clip = lambda path, out, **kw: {"path": path, "in": 0, "out": out, "speed": 1, "zoom": 1, "panX": 0,
                                    "panY": 0, "audio": True, "sourceDuration": 4, "still": False,
                                    "motion": "none", **kw}
    l = probe(media["landscape"])
    p = probe(media["portrait"])
    return {
        "version": 1,
        "clips": [clip(media["landscape"], 2.5, width=l.width, height=l.height, transition="iris",
                       transitionSeconds=0.5, zoom=1.3, panX=0.4),
                  clip(media["portrait"], 2.5, width=p.width, height=p.height, speed=1.5)],
        "layers": [clip(media["portrait"], 1.5, width=p.width, height=p.height, start=0.5, scale=0.4,
                        x=0.75, y=0.25, row=0)],
        "music": {"path": media["song"], "volume": 0.4, "offset": 1.0, "duck": True},
        "overlays": [{"text": "Parity check", "start": 0.2, "end": 2.5, "x": 0.5, "y": 0.2, "size": 96,
                      "animation": "fade", "style": "plain"}],
        "effects": [{"kind": "vignette", "start": 1.0, "end": 3.0, "intensity": 0.7, "speed": 0.5}],
        "words": [{"text": "one", "start": 0.3, "end": 0.7}, {"text": "two", "start": 0.7, "end": 1.2}],
        "captionStyle": "bold",
        "look": {"exposure": 0.1, "contrast": 0.2, "saturation": 0.1, "temperature": 0.2, "lut": "",
                 "filter": "golden-hour", "filterAmount": 0.8, "grade": {"gain": {"x": 0.2, "y": 0.1, "master": 0.1}}},
        "platform": "instagram",
    }


@pytest.mark.slow
@pytest.mark.skipif(not os.access(CPP, os.X_OK), reason="the C++ Reelcut build is not here")
def test_matches_the_cpp_export(media, tmp_path):
    data = old_project(media)
    old = tmp_path / "old.reel"
    old.write_text(json.dumps(data))
    cpp_out, py_out = str(tmp_path / "cpp.mp4"), str(tmp_path / "py.mp4")
    env = {**os.environ, "QT_QPA_PLATFORM": "offscreen"}
    run = subprocess.run([CPP, "export", str(old), cpp_out, "--json"], capture_output=True, text=True,
                         env=env, timeout=600)
    assert run.returncode == 0, run.stderr
    assert json.loads(run.stdout.strip().splitlines()[-1]).get("ok") is True, run.stdout
    export(convert_old(data, tmp_path), py_out)
    for out in (cpp_out, py_out):
        info = probe(out)
        assert (info.width, info.height) == (1080, 1920) and info.duration > 3, out
        assert info.has_audio, f"{out} has no audio"
    assert probe(py_out).duration == pytest.approx(probe(cpp_out).duration, abs=0.05)
    lp, lc = loudness(py_out), loudness(cpp_out)
    assert lp > -60 and lc > -60, f"silent render: py {lp}, cpp {lc} LUFS"
    assert lp == pytest.approx(lc, abs=1.0)
    assert ssim(py_out, cpp_out) >= 0.95
    worst = min_frame_ssim(py_out, cpp_out, str(tmp_path / "ssim.log"))
    assert worst >= 0.90, f"worst frame ssim {worst}"
    for name, (t, box) in MOMENTS.items():
        assert crop_ssim(py_out, cpp_out, t, box) >= 0.95, f"{name} differs at {t}s"
