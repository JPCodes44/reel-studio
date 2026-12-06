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
from .core import projectfile, timeline
from .core.model import Project, ValidationError, check_color
from .core.render import graph
from .core.render.fisheye import FisheyeError
from .core.render.fonts import FontError
from .core.render.prepare import prepare
from .media import MediaError, probe


FFMPEG = "ffmpeg"
STALL_SECONDS = 60  # an export whose out_time hasn't moved this long is stuck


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


def _check(project: Project, accent: str) -> None:
    project.validate()
    try:
        check_color("accent", accent if accent is not None else "")
    except ValidationError as e:
        raise ExportError(f"Bad caption accent: {e}") from None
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

    When `expected` is set, ffmpeg is also stopped if its out_time hasn't moved for STALL_SECONDS.
    The callback runs on the calling thread. Whatever happens, no ffmpeg is left running."""
    limit = max(120.0, expected * 30.0) if timeout is None else timeout
    stall = STALL_SECONDS if expected > 0 else None
    start = clock.monotonic()
    deadline = start + limit
    proc = subprocess.Popen([FFMPEG, *args], cwd=cwd, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                            encoding="utf-8", errors="replace", bufsize=1)
    killed = ""
    threads: list[threading.Thread] = []
    try:
        ticks: queue.Queue[float] = queue.Queue()
        tail: deque[str] = deque(maxlen=60)
        moved = {"time": -1, "at": start}  # furthest out_time seen, and when it last moved

        def read_progress():
            for line in proc.stdout:
                if line.startswith("out_time_us=") and expected > 0:
                    try:
                        us = int(line.split("=", 1)[1])
                    except ValueError:
                        continue
                    if us > moved["time"]:
                        moved["time"], moved["at"] = us, clock.monotonic()
                    ticks.put(min(max(us / 1e6 / expected, 0.0), 1.0))

        def read_errors():
            for line in proc.stderr:
                tail.append(line)

        for f in (read_progress, read_errors):
            threads.append(threading.Thread(target=f, daemon=True))
            threads[-1].start()
        while True:
            try:
                value = ticks.get(timeout=0.1)
            except queue.Empty:
                if proc.poll() is not None:
                    break
            else:
                if progress:
                    progress(value)
            now = clock.monotonic()
            if now > deadline:
                killed = "\nffmpeg took too long and was stopped."
                break
            # Before the first tick ffmpeg may still be opening inputs or starting NVENC: allow longer.
            if stall is not None and now - moved["at"] > (stall if moved["time"] >= 0 else 3 * stall):
                killed = f"\nffmpeg made no progress for {stall:g} s and was stopped."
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
    return proc.returncode == 0 and not killed, "".join(tail) + killed


def _part_path(output: str) -> str:
    """A fresh, unique temporary file next to `output`, so the final os.replace is atomic."""
    folder, name = os.path.split(output)
    fd, part = tempfile.mkstemp(dir=folder, prefix=f".{name}.", suffix=".part.mp4")
    try:
        # mkstemp makes 0600; the export should get the mode a normal new file (or the old output) has.
        os.fchmod(fd, projectfile.mode_for(output))
    finally:
        os.close(fd)
    return part


def export(project: Project, output, *, accent: str = C.DEFAULT_ACCENT, masks: dict[str, str] | None = None,
           encoders: tuple[str, ...] = ("h264_nvenc", "libx264"), progress: Callable[[float], None] | None = None,
           timeout: float | None = None, width: int = C.WIDTH) -> ExportResult:
    """`timeout` is each encoder's own budget (default 30x the reel, at least 120 s).
    `width` below 1080 renders a smaller copy (draft renders); it must be even and at least 180."""
    if isinstance(width, bool) or not isinstance(width, int) or width % 2 or not 180 <= width <= C.WIDTH:
        raise ExportError(f"Export width must be an even number from 180 to {C.WIDTH}, got {width!r}")
    _check(project, accent)
    render, usable, warnings = _usable_masks(project, masks or {})
    total = timeline.duration(render)
    output = os.path.abspath(output)
    budget = max(120.0, total * 30.0) if timeout is None else timeout
    failures: list[str] = []
    part = None
    try:
        Path(output).parent.mkdir(parents=True, exist_ok=True)
        part = _part_path(output)
        with tempfile.TemporaryDirectory(prefix="reelcut-export-") as work:
            assets = prepare(render, work, accent, usable, part)
            # Not every NVIDIA setup can encode (drivers, sessions in use); the CPU always can.
            # Each encoder gets its own budget, so a hung NVENC can't eat the fallback's time.
            for encoder in encoders:
                assets.encoder = encoder
                assets.width = width
                ok, errors = run_ffmpeg(graph.export_args(render, assets), work, total, progress, budget)
                if ok:
                    try:
                        _verify(part, total, width)
                    except ExportError as e:
                        failures.append(f"{encoder}: {e}")
                    else:
                        os.replace(part, output)
                        part = None
                        if progress:
                            progress(1.0)
                        if failures:
                            warnings = warnings + [f"{encoders[0]} failed, used {encoder} instead"]
                        return ExportResult(output, encoder, total, warnings)
                else:
                    failures.append(f"{encoder}: {_tail(errors)}")
    except (OSError, FontError, FisheyeError) as e:
        raise ExportError(f"Export failed: {e}") from None
    finally:
        if part is not None:
            Path(part).unlink(missing_ok=True)
    raise ExportError("Export failed:\n" + "\n".join(failures))


def _verify(output: str, total: float, width: int = C.WIDTH) -> None:
    height = round(width * C.HEIGHT / C.WIDTH / 2) * 2
    try:
        info = probe(output)
    except MediaError as e:
        raise ExportError(f"Export produced no readable file: {e}") from None
    if (info.width, info.height) != (width, height) or not info.has_audio:
        raise ExportError(f"Export produced a {info.width}x{info.height} file (audio: {info.has_audio}).")
    if abs(info.duration - total) > 0.15:
        raise ExportError(f"Export produced {info.duration:.2f} s, expected {total:.2f} s.")


def render_frame(project: Project, time: float, width: int = 540, *, accent: str = C.DEFAULT_ACCENT,
                 masks: dict[str, str] | None = None) -> bytes:
    _check(project, accent)
    render, usable, _ = _usable_masks(project, masks or {})
    with tempfile.TemporaryDirectory(prefix="reelcut-frame-") as work:
        try:
            assets = prepare(render, work, accent, usable)
        except (OSError, FontError, FisheyeError) as e:
            raise ExportError(f"Rendering the frame failed: {e}") from None
        try:
            ok, errors = run_ffmpeg(graph.frame_args(render, assets, time, "frame.png", width), work, timeout=120)
        except OSError as e:  # no ffmpeg installed, for one
            raise ExportError(f"Rendering the frame failed: {e}") from None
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
