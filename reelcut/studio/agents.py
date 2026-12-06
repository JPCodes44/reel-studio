"""Launching Claude Code or Codex in a terminal, in the workspace, with a ready prompt (like CarouselStudio)."""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

from .workspace import check_slug

AGENTS = ("claude", "codex")
REPO = Path(__file__).resolve().parents[2]
# Agents run in the workspace, where `reelcut` is usually not on PATH.
REELCUT = f"uv run --project {REPO} reelcut"


def available() -> list[str]:
    return [a for a in AGENTS if shutil.which(a)]


def prompt(task: str, *, slug: str = "", note: str = "", brief: str = "") -> str:
    if task == "new":
        about = f": {brief.strip()}" if brief.strip() else ""
        return (f"Read AGENTS.md, then make a new reel{about}. Start with `{REELCUT} context` and read "
                ".context/pack.md fully. Pick a short lowercase slug, write reels/<slug>/spec.json, then run "
                f"`{REELCUT} lint <slug>` until it reports no errors, `{REELCUT} render <slug> --draft`, and check "
                f"frames with `{REELCUT} frame <slug> <seconds>` before telling me it's ready.")
    if task == "revise":
        check_slug(slug)
        change = note.strip() or "make the hook stronger and fix any lint warnings"
        return (f"Read AGENTS.md. Revise reels/{slug}/spec.json: {change}. Run `{REELCUT} context` and read "
                f".context/pack.md first, then `{REELCUT} lint {slug}` until it is clean and "
                f"`{REELCUT} render {slug} --draft`; check frames with `{REELCUT} frame {slug} <seconds>`.")
    raise ValueError(f"unknown task {task!r}")


def launch(root: Path, agent: str, text: str) -> None:
    if agent not in AGENTS or not shutil.which(agent):
        raise ValueError(f"{agent!r} is not installed")
    if shutil.which("omarchy-agent"):
        cmd = ["omarchy-agent", "--agent", agent, "--prompt", text]
    else:
        cmd = ["xdg-terminal-exec", agent, text]
    # Detached on purpose: the terminal outlives the request, so no timeout applies.
    subprocess.Popen(cmd, cwd=root, start_new_session=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def open_path(path: Path) -> None:
    subprocess.Popen(["xdg-open", str(path)], start_new_session=True, stdout=subprocess.DEVNULL,
                     stderr=subprocess.DEVNULL)
