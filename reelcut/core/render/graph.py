"""The whole ffmpeg invocation for a project. A port of exportArgs/frameArgs in src/exportgraph.cpp."""

from __future__ import annotations

from dataclasses import dataclass, field

from .. import constants as C
from .. import timeline
from ..model import Project
from . import clips as clipgraph
from .fx import body_statements, effect_chain
from .util import even, num, qround

W, H = C.WIDTH, C.HEIGHT
TO_420 = "scale=flags=lanczos+accurate_rnd+full_chroma_int,format=yuv420p"


@dataclass
class Assets:
    output: str = ""
    encoder: str = "h264_nvenc"
    ass_file: str = ""
    lut_file: str = ""
    filter_file: str = ""
    grade_file: str = ""
    clip_grades: dict[str, str] = field(default_factory=dict)
    text_images: dict[str, str] = field(default_factory=dict)
    masks: dict[str, str] = field(default_factory=dict)
    width: int = W  # output width; below W the picture is scaled down at the end (draft renders)


class _Inputs:
    """Numbers ffmpeg inputs in the order they are added."""

    def __init__(self):
        self.args: list[str] = []
        self.count = 0

    def add(self, args: list[str]) -> int:
        self.args += args
        self.count += 1
        return self.count - 1


def _base(project: Project) -> str:
    return "[vlay]" if project.overlay_clips() else "[vcat]"


def _layer_chains(project: Project, inputs: list[int]) -> list[str]:
    out: list[str] = []
    below = "[vcat]"
    layers = project.overlay_clips()
    for k, clip in enumerate(layers):
        place = clip.place
        w, h = max(2, even(W * place.scale)), max(2, even(H * place.scale))
        x, y = qround(place.x * W - w / 2), qround(place.y * H - h / 2)
        pad = f"[ly{k}]"
        nxt = "[vlay]" if k == len(layers) - 1 else f"[vl{k}]"
        picture = clipgraph.clip_video_chain(clip, f"[{inputs[k]}:v]", project.fps)
        if w != W or h != H:
            picture += f",scale={w}:{h}:flags=lanczos"
        out.append(f"{picture},setpts=PTS+{num(place.start)}/TB{pad}")
        out.append(f"{below}{pad}overlay=x={x}:y={y}:eof_action=pass:"
                   f"enable='between(t,{num(place.start)},{num(timeline.overlay_end(clip))})'{nxt}")
        below = nxt
    return out


def _layer_audio(project: Project, inputs: list[int], graph: list[str]) -> list[str]:
    labels = []
    for k, clip in enumerate(project.overlay_clips()):
        if not clip.audio or clip.still:
            continue
        chain = f"[{inputs[k]}:a]atrim=start={num(clip.in_)}:end={num(clip.out)},asetpts=PTS-STARTPTS"
        if clip.speed != 1.0:
            chain += "," + clipgraph.atempo_chain(clip.speed)
        label = f"[la{k}]"
        graph.append(f"{chain},{clipgraph.AUDIO_FORMAT},adelay={qround(clip.place.start * 1000)}:all=1{label}")
        labels.append(label)
    return labels


def _effect_chains(project: Project) -> list[str]:
    out: list[str] = []
    label = _base(project)
    for i, e in enumerate(project.effects):
        nxt = "[vfx]" if i == len(project.effects) - 1 else f"[vfx{i}]"
        out += effect_chain(e, label, nxt, i, project.fps)
        label = nxt
    return out


def _video_finish(project: Project, assets: Assets, text_inputs: dict[int, int]) -> str:
    video: list[str] = []
    look = project.look
    if not look.is_neutral():
        video.append(f"eq=brightness={num(look.exposure * 0.25)}:contrast={num(1.0 + look.contrast * 0.5)}:"
                     f"saturation={num(1.0 + look.saturation)}")
        if look.temperature != 0.0:
            video.append(f"colortemperature=temperature={qround(6500 - look.temperature * 2500)}")
    if assets.grade_file:
        video.append(f"lut3d=file={assets.grade_file}:interp=tetrahedral")
    if assets.filter_file:
        video.append(f"lut3d=file={assets.filter_file}:interp=tetrahedral")
    if assets.lut_file:
        video.append(f"lut3d=file={assets.lut_file}")
    has_text = bool(assets.ass_file) or bool(text_inputs)
    if has_text:
        video.append("format=yuv444p")  # draw text at full color resolution, then down to 4:2:0
    if assets.ass_file:
        video.append(f"ass=filename={assets.ass_file}")
    finish = "," + TO_420 if has_text else ""
    label = "[vfx]" if project.effects else _base(project)
    body = ",".join(video) if video else "null"
    if not text_inputs:
        return f"{label}{body}{finish}[vout]"
    out = [f"{label}{body}[vlook]"]
    below = "[vlook]"
    order = sorted(text_inputs)
    for k, ti in enumerate(order):
        t = project.texts[ti]
        s, e = num(t.start), num(t.end)
        fades = []
        if t.animation in ("fade", "pop"):
            fades.append(f"fade=t=in:st={s}:d=0.25:alpha=1")
        if t.animation == "slide":
            fades.append(f"fade=t=in:st={s}:d=0.2:alpha=1")
        if t.animation == "fade":
            fades.append(f"fade=t=out:st={num(max(t.start, t.end - 0.15))}:d=0.15:alpha=1")
        y = f"'160*max(0,1-(t-{s})/0.25)'" if t.animation == "slide" else "0"
        pad = f"[ft{k}]"
        last = k == len(order) - 1
        nxt = "[vout]" if last else f"[vt{k}]"
        out.append(f"[{text_inputs[ti]}:v]format=rgba{',' + ','.join(fades) if fades else ''}{pad}")
        out.append(f"{below}{pad}overlay=x=0:y={y}:enable='between(t,{s},{e})':format=yuv444"
                   f"{finish if last else ''}{nxt}")
        below = nxt
    return ";".join(out)


def _inputs(project: Project, assets: Assets, with_music: bool):
    inputs = _Inputs()
    for clip in project.clips:
        inputs.add(clipgraph.input_args(clip, project.fps))
    music = inputs.add(["-i", project.music.path]) if with_music and project.music.path else None
    masks = {}
    for i, clip in enumerate(project.clips):
        if clip.body and clip.id in assets.masks:
            masks[i] = inputs.add(["-i", assets.masks[clip.id]])
    texts = {}
    for i, t in enumerate(project.texts):
        if t.id in assets.text_images:
            texts[i] = inputs.add(["-loop", "1", "-framerate", str(project.fps), "-t", num(t.end + 0.1),
                                   "-i", assets.text_images[t.id]])
    layers = [inputs.add(clipgraph.input_args(c, project.fps)) for c in project.overlay_clips()]
    return inputs, music, masks, texts, layers


def _grades(project: Project, assets: Assets) -> dict[int, str]:
    return {i: assets.clip_grades[c.id] for i, c in enumerate(project.clips) if c.id in assets.clip_grades}


def export_args(project: Project, assets: Assets) -> list[str]:
    total = timeline.duration(project)
    inputs, music, masks, texts, layers = _inputs(project, assets, with_music=True)
    args = ["-hide_banner", "-nostdin", "-y", "-progress", "pipe:1", "-nostats"] + inputs.args
    graph = clipgraph.clip_chains(project, True, True, clipgraph.AUDIO_FORMAT, masks, _grades(project, assets),
                                  body_statements)
    graph += clipgraph.join_clips(project, True, True)
    graph += _layer_chains(project, layers)
    graph += _effect_chains(project)
    finish = _video_finish(project, assets, texts)
    if assets.width != W:
        finish = finish[: finish.rindex("[vout]")] + f",scale={assets.width}:-2[vout]"
    graph.append(finish)

    voice = "[acat]"
    layer_sound = _layer_audio(project, layers, graph)
    if layer_sound:
        graph.append(f"{voice}{''.join(layer_sound)}amix=inputs={len(layer_sound) + 1}:duration=first:normalize=0[alay]")
        voice = "[alay]"
    if music is not None:
        graph.append(f"[{music}:a]atrim=start={num(project.music.offset)}:duration={num(total)},asetpts=PTS-STARTPTS,"
                     f"volume={num(project.music.volume)},{clipgraph.AUDIO_FORMAT}[mus]")
        track = "[mus]"
        if project.music.duck:
            graph.append(f"{voice}asplit=2[voice][key]")
            graph.append("[mus][key]sidechaincompress=threshold=0.03:ratio=8:attack=20:release=400[ducked]")
            voice, track = "[voice]", "[ducked]"
        graph.append(f"{voice}{track}amix=inputs=2:duration=first:normalize=0[mix]")
        voice = "[mix]"
    # A reel with no sound is left alone: loudnorm turns crossfaded digital silence into NaN samples AAC rejects.
    has_sound = bool(project.music.path) or any(c.audio and not c.still for c in project.clips + project.overlay_clips())
    graph.append(f"{voice}{'loudnorm=I=-14:TP=-1.5:LRA=11,' if has_sound else ''}aresample=48000[aout]")

    args += ["-filter_complex", ";".join(graph), "-map", "[vout]", "-map", "[aout]"]
    if assets.encoder == "h264_nvenc":
        args += ["-c:v", "h264_nvenc", "-preset", "p5", "-rc", "vbr", "-cq", "18", "-b:v", "0",
                 "-maxrate", "20M", "-bufsize", "40M"]
    else:
        draft = assets.width != W
        args += ["-c:v", assets.encoder, "-preset", "veryfast" if draft else "medium", "-crf", "23" if draft else "17"]
    args += ["-profile:v", "high", "-pix_fmt", "yuv420p", "-r", str(project.fps), "-g", str(project.fps * 2),
             "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-ac", "2", "-movflags", "+faststart",
             "-t", num(total), assets.output]
    return args


def frame_args(project: Project, assets: Assets, time: float, png: str, width: int) -> list[str]:
    inputs, _, masks, texts, layers = _inputs(project, assets, with_music=False)
    args = ["-hide_banner", "-nostdin", "-y", "-loglevel", "error"] + inputs.args
    graph = clipgraph.clip_chains(project, True, False, "", masks, _grades(project, assets), body_statements)
    graph += clipgraph.join_clips(project, True, False)
    graph += _layer_chains(project, layers)
    graph += _effect_chains(project)
    finish = _video_finish(project, assets, texts)
    graph.append(finish[: finish.rindex("[vout]")] + f",scale={width}:-2[vout]")
    last_frame = max(0.0, timeline.duration(project) - 1.0 / project.fps)
    # Seeking the output keeps every filter's timing (captions, speed) exact.
    args += ["-filter_complex", ";".join(graph), "-map", "[vout]", "-ss", num(min(max(time, 0.0), last_frame)),
             "-frames:v", "1", png]
    return args
