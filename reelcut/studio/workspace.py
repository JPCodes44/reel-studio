"""Where Reel Studio keeps its files: ~/ReelStudio by default, $REELCUT_HOME when set."""

from __future__ import annotations

import os
import re
import tempfile
from pathlib import Path

SLUG = re.compile(r"[a-z0-9][a-z0-9-]{0,63}")
FOLDERS = ("context", "media", "reels", "performance", ".context")


class WorkspaceError(ValueError):
    pass


def home() -> Path:
    env = os.environ.get("REELCUT_HOME")
    return Path(env).expanduser().resolve() if env else (Path.home() / "ReelStudio").resolve()


def ensure(root: Path | None = None) -> Path:
    root = root or home()
    for name in FOLDERS:
        (root / name).mkdir(parents=True, exist_ok=True)
    return root


def check_slug(slug: object) -> str:
    if not isinstance(slug, str) or not SLUG.fullmatch(slug):
        raise WorkspaceError(f"bad reel name {slug!r}: use lowercase letters, digits and dashes (max 64)")
    return slug


def reel_dir(root: Path, slug: str) -> Path:
    return root / "reels" / check_slug(slug)


def slugs(root: Path) -> list[str]:
    base = root / "reels"
    if not base.is_dir():
        return []
    return sorted(p.name for p in base.iterdir() if SLUG.fullmatch(p.name) and (p / "spec.json").is_file())


def media_dir(root: Path) -> Path:
    """The media folder: $REELCUT_MEDIA when set, else ~/Videos for the default workspace, else <root>/media.

    A workspace named with $REELCUT_HOME keeps its own media/ folder, so it stays self-contained.
    """
    env = os.environ.get("REELCUT_MEDIA")
    if env:
        return Path(env).expanduser().resolve()
    videos = Path.home() / "Videos"
    if not os.environ.get("REELCUT_HOME") and videos.is_dir():
        return videos.resolve()
    return (root / "media").resolve()


def media_path(root: Path, rel: str) -> Path:
    """A file under the media folder, given relative to it. Paths that climb out of it are refused."""
    if not isinstance(rel, str) or not rel.strip():
        raise WorkspaceError("media file name is empty")
    base = media_dir(root)
    target = (base / rel).resolve()
    if base not in target.parents:
        raise WorkspaceError(f"{rel!r} is not inside media/")
    return target


def media_rel(root: Path, path: Path) -> str:
    return path.resolve().relative_to(media_dir(root)).as_posix()


def atomic_write(path: Path, text: str, mode: int = 0o644) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(text)
            f.flush()
            os.fsync(f.fileno())
        os.chmod(tmp, mode)
        os.replace(tmp, path)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise
