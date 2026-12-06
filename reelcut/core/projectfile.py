"""Reading and writing .reel files: media paths relative to the file, atomic writes."""

from __future__ import annotations

import json
import os
import stat
import tempfile
from pathlib import Path

from .model import Project, ValidationError, from_dict, to_dict


def is_old_format(data: dict) -> bool:
    """A project saved by the C++ Reelcut."""
    return "schema" not in data and ("clips" in data or "version" in data)


def _absolute(value: str | None, base: Path) -> str | None:
    if not value or os.path.isabs(value):
        return value
    return os.path.normpath(base / value)


def _stored(value: str | None, base: Path) -> str | None:
    if not value:
        return value
    value = os.path.abspath(value)
    rel = os.path.relpath(value, base)
    return value if rel.split(os.sep).count("..") > 3 else rel


def load(path) -> Project:
    path = Path(path).resolve()
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, UnicodeDecodeError) as e:
        raise ValidationError(str(path), f"is not valid JSON ({e})") from None
    if not isinstance(data, dict):
        raise ValidationError(str(path), "is not a Reelcut project")
    if is_old_format(data):
        raise ValidationError(str(path), "is an old Reelcut project: convert it with `reelcut import`")
    if data.get("schema") != 1:
        raise ValidationError(str(path), f"has schema {data.get('schema')!r}; this Reelcut reads schema 1")
    project = from_dict(Project, data, "project")
    base = path.parent
    for track in project.tracks:
        for clip in track.items:
            clip.path = _absolute(clip.path, base)
    project.music.path = _absolute(project.music.path, base)
    project.look.lut = _absolute(project.look.lut, base)
    project.validate()
    return project


def dumps(project: Project, base_dir) -> str:
    base = Path(base_dir)
    data = to_dict(project)
    for track in data["tracks"]:
        for item in track["items"]:
            item["path"] = _stored(item["path"], base)
    data["music"]["path"] = _stored(data["music"]["path"], base)
    data["look"]["lut"] = _stored(data["look"]["lut"], base)
    return json.dumps(data, indent=1, ensure_ascii=False) + "\n"


def current_umask() -> int:
    """The process umask, read without changing it (os.umask(0) would briefly affect other threads)."""
    try:
        for line in Path("/proc/self/status").read_text().splitlines():
            if line.startswith("Umask:"):
                return int(line.split()[1], 8)
    except (OSError, ValueError):
        pass
    umask = os.umask(0)
    os.umask(umask)
    return umask


def mode_for(path) -> int:
    """The mode a written file gets: the existing file's, else the umask default."""
    path = Path(path)
    if path.exists():
        return stat.S_IMODE(os.stat(path).st_mode)
    return 0o666 & ~current_umask()


_mode_for = mode_for


def save(project: Project, path) -> None:
    project.validate()
    path = Path(path).resolve()
    text = dumps(project, path.parent)
    mode = _mode_for(path)
    fd, tmp = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(text)
            f.flush()
            os.fchmod(f.fileno(), mode)
            os.fsync(f.fileno())
        os.replace(tmp, path)
    except BaseException:
        if os.path.exists(tmp):
            os.unlink(tmp)
        raise
