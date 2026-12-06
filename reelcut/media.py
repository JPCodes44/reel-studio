"""What a media file holds, from ffprobe."""

from __future__ import annotations

import json
import os
import subprocess
from dataclasses import dataclass

from .core import constants as C
from .core.model import Clip

IMAGE_CODECS = {"png", "mjpeg", "webp", "bmp", "tiff", "gif", "hevc_image", "av1_image", "jpegxl"}


class MediaError(RuntimeError):
    pass


@dataclass
class MediaInfo:
    path: str
    duration: float
    width: int
    height: int
    has_video: bool
    has_audio: bool
    still: bool
    video_codec: str
    audio_codec: str
    sample_rate: int
    channels: int
    rotation: int = 0


def _rotation(stream: dict) -> int:
    """Degrees a phone asks the picture to be turned: the display matrix, else the older rotate tag."""
    rotation = 0
    try:
        rotation = int(float(stream.get("tags", {}).get("rotate", 0) or 0))
    except (TypeError, ValueError):
        pass
    for side in stream.get("side_data_list", []) or []:
        if isinstance(side, dict) and "rotation" in side:
            try:
                rotation = int(float(side["rotation"]))
            except (TypeError, ValueError):
                pass
    return rotation


def _frames(stream: dict) -> int:
    try:
        return int(stream.get("nb_frames", "1") or 1)
    except ValueError:
        return 1


def probe(path) -> MediaInfo:
    path = os.fspath(path)
    if not os.path.exists(path):
        raise MediaError(f"{path} is missing")
    try:
        out = subprocess.run(["ffprobe", "-v", "error", "-print_format", "json", "-show_format", "-show_streams", path],
                             capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=30)
    except (FileNotFoundError, subprocess.TimeoutExpired) as e:
        raise MediaError(f"ffprobe couldn't run on {path}: {e}") from None
    if out.returncode != 0:
        raise MediaError(f"ffprobe can't read {path}: {out.stderr.strip()}")
    try:
        data = json.loads(out.stdout)
    except json.JSONDecodeError:
        raise MediaError(f"ffprobe gave unreadable output for {path}") from None
    streams = data.get("streams", [])
    # Embedded cover art shows up as a one-frame video stream; it isn't the picture.
    videos = [s for s in streams if s.get("codec_type") == "video" and not s.get("disposition", {}).get("attached_pic")]
    audios = [s for s in streams if s.get("codec_type") == "audio"]
    v = videos[0] if videos else {}
    a = audios[0] if audios else {}
    fmt = data.get("format", {})
    width, height = int(v.get("width") or 0), int(v.get("height") or 0)
    # ffmpeg turns the picture upright on decode, so the size is the displayed one.
    rotation = _rotation(v) if v else 0
    if abs(rotation) % 180 == 90:
        width, height = height, width
    still = bool(v) and (v.get("codec_name") in IMAGE_CODECS and _frames(v) <= 1
                         or "image2" in fmt.get("format_name", "") or fmt.get("format_name", "").endswith("_pipe"))
    return MediaInfo(path=path, duration=float(fmt.get("duration") or 0.0), width=width,
                     height=height, has_video=bool(v), has_audio=bool(a), still=still,
                     video_codec=v.get("codec_name", ""), audio_codec=a.get("codec_name", ""),
                     sample_rate=int(a.get("sample_rate") or 0), channels=int(a.get("channels") or 0), rotation=rotation)


def clip_from_file(path) -> Clip:
    info = probe(path)
    if not info.has_video:
        raise MediaError(f"{info.path} has no picture")
    if info.still:
        return Clip(os.path.abspath(info.path), in_=0.0, out=C.PHOTO_SECONDS, still=True, audio=False,
                    source_duration=C.MAX_PHOTO_SECONDS, width=info.width, height=info.height)
    return Clip(os.path.abspath(info.path), in_=0.0, out=info.duration, source_duration=info.duration,
                audio=info.has_audio, width=info.width, height=info.height)
