"""Per-clip filter chains and joining the main track. A port of the clip parts of src/exportgraph.cpp."""

from __future__ import annotations

import os

from .. import constants as C
from .. import timeline
from ..model import Clip, Project
from .util import even, num, qround

W, H = C.WIDTH, C.HEIGHT
AUDIO_FORMAT = "aformat=sample_fmts=fltp:sample_rates=48000:channel_layouts=stereo"
IMAGE_EXTS = {".jpg", ".jpeg", ".png", ".webp", ".bmp", ".tif", ".tiff", ".heic", ".heif", ".avif"}


def framing_filter(clip: Clip) -> str:
    w = clip.width if clip.width > 0 else W
    h = clip.height if clip.height > 0 else H
    scale = max(W / w, H / h) * min(max(clip.zoom, 1.0), 3.0)
    sw, sh = max(W, even(w * scale)), max(H, even(h * scale))
    x = qround((sw - W) * (min(max(clip.pan_x, -1.0), 1.0) + 1.0) / 2.0)
    y = qround((sh - H) * (min(max(clip.pan_y, -1.0), 1.0) + 1.0) / 2.0)
    return f"scale={sw}:{sh}:flags=lanczos,crop={W}:{H}:{x}:{y}"


def motion_filter(clip: Clip, fps: int) -> str:
    if not clip.still or clip.motion == "none":
        return ""
    n = str(max(1, qround(clip.duration * fps)))
    y = "ih/2-ih/zoom/2"
    if clip.motion == "zoom-in":
        z, x = f"1+0.12*on/{n}", "iw/2-iw/zoom/2"
    elif clip.motion == "zoom-out":
        z, x = f"1.12-0.12*on/{n}", "iw/2-iw/zoom/2"
    elif clip.motion == "pan-left":
        z, x = "1.12", f"(iw-iw/zoom)*(1-on/{n})"
    else:
        z, x = "1.12", f"(iw-iw/zoom)*on/{n}"
    return f"scale={W * 2}:{H * 2}:flags=bicubic,zoompan=z='{z}':x='{x}':y='{y}':d=1:s={W}x{H}:fps={fps}"


def atempo_chain(speed: float) -> str:
    stages = []
    rest = min(max(speed, 0.25), 4.0)
    while rest < 0.5:
        stages.append("atempo=0.5")
        rest /= 0.5
    stages.append(f"atempo={num(rest, 4)}")
    return ",".join(stages)


def clip_video_chain(clip: Clip, input_label: str, fps: int) -> str:
    if clip.still:
        motion = motion_filter(clip, fps)
        return (f"{input_label}trim=duration={num(clip.duration)},setpts=PTS-STARTPTS,{framing_filter(clip)}"
                f"{',' + motion if motion else ''},setsar=1,fps={fps},format=yuv420p")
    return (f"{input_label}trim=start={num(clip.in_)}:end={num(clip.out)},setpts=(PTS-STARTPTS)/{num(clip.speed, 4)},"
            f"{framing_filter(clip)},setsar=1,fps={fps},format=yuv420p")


def still_input_args(clip: Clip, fps: int) -> list[str]:
    if not clip.still:
        return []
    ext = os.path.splitext(clip.path)[1].lower()
    # Only the image demuxers take -loop/-framerate; a one-frame video or a GIF loops as a stream.
    args = ["-loop", "1", "-framerate", str(fps)] if ext in IMAGE_EXTS else ["-stream_loop", "-1"]
    return args + ["-t", num(clip.duration + 0.1)]


def input_args(clip: Clip, fps: int) -> list[str]:
    return still_input_args(clip, fps) + ["-i", clip.path]


def clip_chains(project: Project, with_video: bool, with_audio: bool, audio_format: str,
                masks: dict[int, int] | None = None, grades: dict[int, str] | None = None, body=None) -> list[str]:
    masks, grades = masks or {}, grades or {}
    chains: list[str] = []
    for i, c in enumerate(project.clips):
        if with_video:
            picture = clip_video_chain(c, f"[{i}:v]", project.fps)
            if grades.get(i):
                picture += f",lut3d=file={grades[i]}:interp=tetrahedral,format=yuv420p"
            if i in masks and c.body and body is not None:
                chains.append(picture + f"[vb{i}]")
                chains.extend(body(c, f"[vb{i}]", f"[{masks[i]}:v]", f"[v{i}]", i, project.fps))
            else:
                chains.append(picture + f"[v{i}]")
        if not with_audio:
            continue
        if c.audio and not c.still:
            chain = f"[{i}:a]atrim=start={num(c.in_)}:end={num(c.out)},asetpts=PTS-STARTPTS"
            if c.speed != 1.0:
                chain += "," + atempo_chain(c.speed)
            chains.append(f"{chain},{audio_format}[a{i}]")
        else:
            # A clip without sound still needs its length of silence, or later sound slides out of sync.
            chains.append(f"anullsrc=r=48000:cl=stereo,atrim=duration={num(c.duration)},{audio_format}[a{i}]")
    return chains


def join_clips(project: Project, with_video: bool, with_audio: bool) -> list[str]:
    clips = project.clips
    n = len(clips)
    any_overlap = any(timeline.overlap(clips, i) > 0 for i in range(n - 1))
    if not any_overlap or n < 2:
        inputs = "".join((f"[v{i}]" if with_video else "") + (f"[a{i}]" if with_audio else "") for i in range(n))
        return [f"{inputs}concat=n={n}:v={int(with_video)}:a={int(with_audio)}"
                + ("[vcat]" if with_video else "") + ("[acat]" if with_audio else "")]
    starts = timeline.clip_starts(clips)
    out: list[str] = []
    video, audio = "[v0]", "[a0]"
    for i in range(1, n):
        ov = timeline.overlap(clips, i - 1)
        last = i == n - 1
        next_video = "[vcat]" if last else f"[vj{i}]"
        next_audio = "[acat]" if last else f"[aj{i}]"
        if ov > 0:
            xfade = C.TRANSITIONS[clips[i - 1].transition][1]
            if with_video:
                out.append(f"{video}[v{i}]xfade=transition={xfade}:duration={num(ov)}:offset={num(starts[i])}{next_video}")
            if with_audio:
                out.append(f"{audio}[a{i}]acrossfade=d={num(ov)}:c1=tri:c2=tri{next_audio}")
        else:
            # concat hands back a 1/1000000 clock; a later xfade insists on 1/fps.
            if with_video:
                out.append(f"{video}[v{i}]concat=n=2:v=1:a=0,settb=1/{project.fps}{next_video}")
            if with_audio:
                out.append(f"{audio}[a{i}]concat=n=2:v=0:a=1{next_audio}")
        video, audio = next_video, next_audio
    return out
