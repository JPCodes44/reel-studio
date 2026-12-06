"""Running ffmpeg for exports, still frames and photo sets, and checking what comes out."""

from __future__ import annotations

import copy
from collections import deque
import io
import os
import subprocess
import tempfile
import queue
import threading
import time as clock
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

from PIL import Image

from .core import constants as C
from .core import timeline
from .core.model import Project
from .core.render import graph
from .core.render.fonts import FontError
from .core.render.prepare import prepare
from .media import MediaError, probe


FFMPEG = "ffmpeg"


class ExportError(RuntimeError):
    pass


@dataclass
class ExportResult:
    output: str
    encoder: str
    duration: float
    warnings: list[str] = field(default_factory=list)


def _tail(text: str, lines: int = 15) -> str:
    return "\n".join(text.strip().splitlines()[-lines:])


def _check(project: Project) -> None:
    project.validate()
    if not project.clips:
        raise ExportError("The project has no clips.")
    paths = [c.path for c in project.clips + project.overlay_clips()]
    paths += [p for p in (project.music.path, project.look.lut) if p]
    for path in paths:
        if not os.path.exists(path):
            raise ExportError(f"{path} is missing.")


def _usable_masks(project: Project, masks: dict[str, str]) -> tuple[Project, dict[str, str], list[str]]:
    """Body effects render only with a person mask; without one they are left out, with a warning."""
    render = copy.deepcopy(project)
    usable, warnings = {}, []
    for clip in render.clips:
        if not clip.body:
            continue
        mask = masks.get(clip.id)
        if mask and os.path.exists(mask):
            usable[clip.id] = mask
        else:
            warnings.append(f"{os.path.basename(clip.path)}: body effect skipped (no person mask yet)")
            clip.body = None
    return render, usable, warnings


def run_ffmpeg(args: list[str], cwd, expected: float = 0.0, progress: Callable[[float], None] | None = None,
               timeout: float | None = None) -> tuple[bool, str]:
    """Runs ffmpeg, reporting progress from -progress pipe:1. Returns (ok, stderr tail).

    The callback runs on the calling thread. Whatever happens, no ffmpeg is left running."""
    limit = max(120.0, expected * 30.0) if timeout is None else timeout
    deadline = clock.monotonic() + limit
    proc = subprocess.Popen([FFMPEG, *args], cwd=cwd, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                            encoding="utf-8", errors="replace", bufsize=1)
    ticks: queue.Queue[float] = queue.Queue()
    tail: deque[str] = deque(maxlen=60)

    def read_progress():
        for line in proc.stdout:
            if line.startswith("out_time_us=") and expected > 0:
                try:
                    ticks.put(min(max(int(line.split("=", 1)[1]) / 1e6 / expected, 0.0), 1.0))
                except ValueError:
                    pass

    def read_errors():
        for line in proc.stderr:
            tail.append(line)

    threads = [threading.Thread(target=f, daemon=True) for f in (read_progress, read_errors)]
    for th in threads:
        th.start()
    killed = False
    try:
        while True:
            try:
                value = ticks.get(timeout=0.1)
                if progress:
                    progress(value)
                continue
            except queue.Empty:
                pass
            if proc.poll() is not None:
                break
            if clock.monotonic() > deadline:
                killed = True
                break
    finally:
        if proc.poll() is None:
            proc.kill()
        proc.wait()
        for th in threads:
            th.join(timeout=5)
        for stream in (proc.stdout, proc.stderr):
            try:
                stream.close()
            except OSError:
                pass
    text = "".join(tail) + ("\nffmpeg took too long and was stopped." if killed else "")
    return proc.returncode == 0 and not killed, text


def export(project: Project, output, *, accent: str = C.DEFAULT_ACCENT, masks: dict[str, str] | None = None,
           encoders: tuple[str, ...] = ("h264_nvenc", "libx264"), progress: Callable[[float], None] | None = None,
           timeout: float | None = None) -> ExportResult:
    _check(project)
    render, usable, warnings = _usable_masks(project, masks or {})
    total = timeline.duration(render)
    output = os.path.abspath(output)
    part = output + ".part.mp4"  # same folder, so the final os.replace is atomic
    deadline = clock.monotonic() + (max(120.0, total * 30.0) if timeout is None else timeout)
    failures: list[str] = []
    try:
        Path(output).parent.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(prefix="reelcut-export-") as work:
            assets = prepare(render, work, accent, usable, part)
            # Not every NVIDIA setup can encode (drivers, sessions in use); the CPU always can.
            for encoder in encoders:
                remaining = deadline - clock.monotonic()
                if remaining <= 0:
                    failures.append(f"{encoder}: no time left")
                    break
                assets.encoder = encoder
                ok, errors = run_ffmpeg(graph.export_args(render, assets), work, total, progress, remaining)
                if ok:
                    try:
                        _verify(part, total)
                    except ExportError as e:
                        failures.append(f"{encoder}: {e}")
                    else:
                        os.replace(part, output)
                        if progress:
                            progress(1.0)
                        if failures:
                            warnings = warnings + [f"{encoders[0]} failed, used {encoder} instead"]
                        return ExportResult(output, encoder, total, warnings)
                else:
                    failures.append(f"{encoder}: {_tail(errors)}")
                Path(part).unlink(missing_ok=True)
    except (OSError, FontError) as e:
        raise ExportError(f"Export failed: {e}") from None
    finally:
        Path(part).unlink(missing_ok=True)
    raise ExportError("Export failed:\n" + "\n".join(failures))


def _verify(output: str, total: float) -> None:
    try:
        info = probe(output)
    except MediaError as e:
        raise ExportError(f"Export produced no readable file: {e}") from None
    if (info.width, info.height) != (C.WIDTH, C.HEIGHT) or not info.has_audio:
        raise ExportError(f"Export produced a {info.width}x{info.height} file (audio: {info.has_audio}).")
    if abs(info.duration - total) > 0.15:
        raise ExportError(f"Export produced {info.duration:.2f} s, expected {total:.2f} s.")


def render_frame(project: Project, time: float, width: int = 540, *, accent: str = C.DEFAULT_ACCENT,
                 masks: dict[str, str] | None = None) -> bytes:
    _check(project)
    render, usable, _ = _usable_masks(project, masks or {})
    with tempfile.TemporaryDirectory(prefix="reelcut-frame-") as work:
        try:
            assets = prepare(render, work, accent, usable)
        except (OSError, FontError) as e:
            raise ExportError(f"Rendering the frame failed: {e}") from None
        ok, errors = run_ffmpeg(graph.frame_args(render, assets, time, "frame.png", width), work, timeout=120)
        png = Path(work) / "frame.png"
        if not ok or not png.exists():
            raise ExportError("Rendering the frame failed:\n" + _tail(errors))
        return png.read_bytes()


def export_photos(project: Project, folder, *, accent: str = C.DEFAULT_ACCENT) -> list[str]:
    still = copy.deepcopy(project)
    for clip in still.clips:
        clip.motion = "none"  # a photo post doesn't move
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    starts = timeline.clip_starts(still.clips)
    files = []
    for i, clip in enumerate(still.clips):
        # Late enough for text to have finished its entrance.
        png = render_frame(still, starts[i] + min(0.4, clip.duration / 2), C.WIDTH, accent=accent)
        path = folder / f"{i + 1:02d}.jpg"
        Image.open(io.BytesIO(png)).convert("RGB").save(path, "JPEG", quality=95)
        files.append(str(path))
    return files
