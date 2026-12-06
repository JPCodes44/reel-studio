"""Synthetic media made once per test session with ffmpeg's built-in sources."""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest


def _ffmpeg(*args: str) -> None:
    subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", *args], check=True, timeout=120)


@pytest.fixture(scope="session")
def media(tmp_path_factory) -> dict[str, str]:
    d: Path = tmp_path_factory.mktemp("media")
    files = {
        "landscape": d / "landscape.mp4",
        "portrait": d / "portrait.mp4",
        "silent": d / "silent.mp4",
        "photo": d / "photo.png",
        "song": d / "song.m4a",
        "mask": d / "mask.mp4",
    }
    _ffmpeg("-f", "lavfi", "-i", "testsrc2=size=1280x720:rate=30:duration=4",
            "-f", "lavfi", "-i", "sine=frequency=440:duration=4",
            "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", "-shortest", str(files["landscape"]))
    _ffmpeg("-f", "lavfi", "-i", "smptehdbars=size=720x1280:rate=30:duration=4",
            "-f", "lavfi", "-i", "sine=frequency=660:duration=4",
            "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", "-shortest", str(files["portrait"]))
    _ffmpeg("-f", "lavfi", "-i", "testsrc=size=1080x1920:rate=30:duration=3",
            "-c:v", "libx264", "-pix_fmt", "yuv420p", str(files["silent"]))
    _ffmpeg("-f", "lavfi", "-i", "mandelbrot=size=1200x1600", "-frames:v", "1", str(files["photo"]))
    _ffmpeg("-f", "lavfi", "-i", "sine=frequency=220:duration=12", "-c:a", "aac", str(files["song"]))
    # A white disc on black: stands in for a person mask.
    _ffmpeg("-f", "lavfi", "-i", "color=black:size=1280x720:rate=30:duration=4",
            "-vf", "geq=lum='if(lt(hypot(X-640,Y-360),250),255,0)':cb=128:cr=128",
            "-c:v", "libx264", "-pix_fmt", "yuv420p", str(files["mask"]))
    return {k: str(v) for k, v in files.items()}
