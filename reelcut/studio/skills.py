"""Style skills: instruction folders (SKILL.md) a storyboard can ask for, so the reel is made in that style.

They live in <workspace>/skills/<name>/, seeded from the ones that ship with Reel Studio; a folder the user adds there
shows up too. One whose reelstudio.json names a "workflow" stands for that prompt card of the Workflows page: the
copied storyboard is then the card's whole prompt, with the storyboard as its story. Ticking one on a storyboard names it in the storyboard's text and turns it on for Claude Code and
Codex, by linking the folder into ~/.claude/skills and ~/.codex/skills.
"""

from __future__ import annotations

import json
import os
import re
import shutil
from pathlib import Path
from typing import Any

from .workspace import WorkspaceError

BUNDLED = Path(__file__).resolve().parent / "skills"
NAME = re.compile(r"[a-z0-9][a-z0-9-]{0,63}")
AGENTS = {"claude": ".claude", "codex": ".codex"}  # the folder in the home directory that holds its skills/
MAX_SKILLS = 12  # per storyboard


def base(root: Path) -> Path:
    return root / "skills"


def agents_home() -> Path:
    env = os.environ.get("REELCUT_AGENTS_HOME")  # tests point this away from the real home
    return Path(env) if env else Path.home()


def seed(root: Path) -> None:
    """Copies the skills that ship with Reel Studio into the workspace; one already there is left as it is."""
    if not BUNDLED.is_dir():
        return
    for src in sorted(BUNDLED.iterdir()):
        dest = base(root) / src.name
        if (src / "SKILL.md").is_file() and not dest.exists():
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copytree(src, dest)


def _front(text: str) -> dict[str, str]:
    """The name and description from a SKILL.md's front matter (plain `key: value` lines)."""
    if not text.startswith("---"):
        return {}
    head = text[3:].split("\n---", 1)[0]
    return {m.group(1): m.group(2).strip().strip("\"'") for m in re.finditer(r"^([a-z_-]+):[ \t]*(.+)$", head, re.M)}


def _workflow(meta: dict[str, Any]) -> dict[str, Any] | None:
    """The prompt card a skill stands for: its id, the card field the storyboard's text goes into, and any other
    field values. None when the skill is an ordinary one (or the entry is malformed)."""
    w = meta.get("workflow")
    if not (isinstance(w, dict) and isinstance(w.get("id"), str) and isinstance(w.get("field"), str)):
        return None
    values = w.get("values") if isinstance(w.get("values"), dict) else {}
    return {"id": w["id"], "field": w["field"], "values": values}


def _link(name: str, agent: str) -> Path:
    return agents_home() / AGENTS[agent] / "skills" / name


def enabled(name: str) -> list[str]:
    """The agents that have a skill of this name."""
    return [a for a in AGENTS if (_link(name, a) / "SKILL.md").is_file()]


def catalogue(root: Path) -> list[dict[str, Any]]:
    seed(root)
    out = []
    folder = base(root)
    for d in sorted(folder.iterdir()) if folder.is_dir() else []:
        file = d / "SKILL.md"
        if not (NAME.fullmatch(d.name) and file.is_file()):
            continue
        try:
            front = _front(file.read_text(encoding="utf-8"))
            meta = json.loads((d / "reelstudio.json").read_text(encoding="utf-8")) if (d / "reelstudio.json").is_file() else {}
        except (OSError, ValueError):
            continue
        meta = meta if isinstance(meta, dict) else {}
        about = front.get("description", "")
        out.append({"name": d.name, "label": str(meta.get("label") or d.name.replace("-", " ").capitalize()),
                    "group": str(meta.get("group") or "Other"), "description": about,
                    "prompt": str(meta.get("prompt") or about), "path": str(file), "enabled": enabled(d.name),
                    "workflow": _workflow(meta)})
    order = {"Story": 0, "Look": 1, "Production": 2}
    return sorted(out, key=lambda s: (order.get(s["group"], 3), s["label"].lower()))


def check(root: Path, names: object) -> list[str]:
    """A storyboard's skills: names from the catalogue, each once, in the order given."""
    if not isinstance(names, list) or len(names) > MAX_SKILLS:
        raise WorkspaceError(f"skills must be a list of at most {MAX_SKILLS} names")
    known = {s["name"] for s in catalogue(root)}
    out: list[str] = []
    for n in names:
        if n not in known:
            raise WorkspaceError(f"there is no skill {n!r} in {base(root)}")
        if n not in out:
            out.append(n)
    return out


def enable(root: Path, name: str) -> list[str]:
    """Turns a skill on for Claude Code and Codex: a link to it in each one's skills folder. An agent that isn't
    set up here is skipped, and a skill of that name the user already has is never replaced."""
    src = base(root) / name
    if not (NAME.fullmatch(name) and (src / "SKILL.md").is_file()):
        raise WorkspaceError(f"there is no skill {name!r} in {base(root)}")
    for agent, dot in AGENTS.items():
        if not (agents_home() / dot).is_dir():
            continue
        link = _link(name, agent)
        if link.is_symlink() and not link.exists():
            link.unlink()  # ours, pointing at a workspace that moved
        if not link.exists():
            link.parent.mkdir(parents=True, exist_ok=True)
            link.symlink_to(src, target_is_directory=True)
    return enabled(name)
