"""Renders a reel: lint, convert to the engine's Project, export, then poster and caption.txt."""

from __future__ import annotations

import os
import subprocess
from collections.abc import Callable
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

from ..core import constants as C
from ..export import ExportError, export, render_frame
from .convert import Probe, to_project
from .lint import lint
from .spec import caption_text, load_spec
from .workspace import atomic_write, reel_dir

DRAFT_WIDTH = 540
POSTER_TIMEOUT_S = 60


@dataclass
class RenderResult:
    ok: bool
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    output: str | None = None

    def as_dict(self) -> dict[str, Any]:
        return asdict(self)


def output_path(folder: Path, draft: bool) -> Path:
    return folder / "out" / ("draft.mp4" if draft else "reel.mp4")


def make_poster(video: Path, poster: Path) -> str | None:
    """A 540-wide JPG from half a second in. Returns a warning, or None when it worked."""
    try:
        out = subprocess.run(
            ["ffmpeg", "-hide_banner", "-loglevel", "error", "-nostdin", "-y", "-ss", "0.5", "-i", str(video),
             "-frames:v", "1", "-vf", "scale=540:-2", "-q:v", "3", str(poster)],
            capture_output=True, text=True, timeout=POSTER_TIMEOUT_S)
    except (OSError, subprocess.TimeoutExpired) as e:
        return f"poster: {e}"
    return None if out.returncode == 0 and poster.exists() else f"poster: {out.stderr.strip()[-300:]}"


def render_reel(root: Path, slug: str, *, draft: bool = False, progress: Callable[[float], None] | None = None,
                timeout: float | None = None, probe: Probe | None = None,
                export_fn: Callable[..., Any] | None = None) -> RenderResult:
    export_fn = export_fn or export
    folder = reel_dir(root, slug)
    spec_ns = (folder / "spec.json").stat().st_mtime_ns  # the spec this render is built from, not the one at the end
    spec = load_spec(folder / "spec.json")
    issues = lint(spec, root, slug, probe=probe)
    errors = [str(i) for i in issues if i.level == "error"]
    warnings = [str(i) for i in issues if i.level == "warning"]
    if errors:
        return RenderResult(False, errors, warnings)
    project = to_project(spec, root, slug, probe=probe)
    output = output_path(folder, draft)
    try:
        result = export_fn(project, output, width=DRAFT_WIDTH if draft else C.WIDTH, progress=progress,
                           timeout=timeout)
    except ExportError as e:
        return RenderResult(False, [str(e)], warnings)
    warnings += result.warnings
    try:  # freshness is "video mtime >= spec mtime", so stamp the video with the spec it came from: a spec saved
        os.utime(output, ns=(output.stat().st_atime_ns, spec_ns))  # during the render then reads as newer (stale)
    except OSError:
        pass
    poster = folder / "out/poster.jpg"
    if not draft or not poster.exists():
        problem = make_poster(output, poster)
        if problem:
            warnings.append(problem)
    atomic_write(folder / "out/caption.txt", caption_text(spec) + "\n")
    return RenderResult(True, [], warnings, str(output))


def frame_reel(root: Path, slug: str, seconds: float, width: int = 540, *, probe: Probe | None = None) -> Path:
    folder = reel_dir(root, slug)
    project = to_project(load_spec(folder / "spec.json"), root, slug, probe=probe)
    png = render_frame(project, seconds, width)
    path = folder / "out" / f"frame-{seconds:.2f}.png"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(png)
    return path
