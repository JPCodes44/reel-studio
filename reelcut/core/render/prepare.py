"""Writes the small files a render needs into its work folder and says where they are."""

from __future__ import annotations

import shutil
from pathlib import Path

from .. import constants as C
from ..model import Project
from . import ass, fisheye, looks
from .graph import Assets


def prepare(project: Project, workdir, accent: str = C.DEFAULT_ACCENT, masks: dict[str, str] | None = None,
            output: str = "", encoder: str = "h264_nvenc") -> Assets:
    work = Path(workdir)
    assets = Assets(output=output, encoder=encoder, masks=dict(masks or {}))
    if project.captions.words or project.texts:
        (work / "captions.ass").write_text(ass.document(project, accent), encoding="utf-8")
        assets.ass_file = "captions.ass"
    if project.look.lut:
        shutil.copyfile(project.look.lut, work / "look.cube")
        assets.lut_file = "look.cube"
    if project.look.filter and project.look.filter_amount > 0:
        (work / "filter.cube").write_text(looks.filter_cube(project.look.filter, project.look.filter_amount))
        assets.filter_file = "filter.cube"
    if not project.look.grade.is_neutral():
        (work / "grade.cube").write_text(looks.grade_cube(project.look.grade))
        assets.grade_file = "grade.cube"
    for i, clip in enumerate(project.clips):
        if not clip.grade.is_neutral():
            name = f"grade{i}.cube"
            (work / name).write_text(looks.grade_cube(clip.grade))
            assets.clip_grades[clip.id] = name
    for i, text in enumerate(project.texts):
        if text.style == "fisheye" and text.text.strip() and text.end > text.start:
            path = work / f"text{i}.png"
            fisheye.render(text).save(path)
            assets.text_images[text.id] = str(path.resolve())
    return assets
