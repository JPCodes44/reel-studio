"""The BlockFrame card: fills the course's own prompt files. A port of fillPrompt in the old app's
BlockFrameWorkflow.js.

The prompt texts are the user's purchased BlockFrame Academy material, copied into blockframe/
next to this file (prompts/*.md, prompts/fixes.txt, prompts/production-template.txt, cast/<id>.md,
worlds/<id>.md) from ~/.claude/skills/blockframe-video/. That is acceptable only because the
JPCodes44/reelcut-py repo is private: keep it private.
"""

from __future__ import annotations

import math
import re
from collections.abc import Callable
from pathlib import Path
from typing import Any

from .engine import Option, Workflow, clean, ids, number, pick

KIT = "~/tools/BlockFrame_Starter_Kit"
DEFAULT_DIR = Path(__file__).resolve().parent / "blockframe"
SOURCE_DIR = "~/.claude/skills/blockframe-video"
Reader = Callable[[str], str]


def reader(folder: str | Path) -> Reader:
    """read(relative path) -> the file's text, or "" when it is missing or outside the folder."""
    base = Path(folder).expanduser().resolve()

    def read(rel: str) -> str:
        target = (base / rel).resolve()
        if base not in target.parents:
            return ""
        try:
            return target.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            return ""

    return read


def fix_options(read: Reader) -> list[Option]:
    """prompts/fixes.txt, one per line: id|label|sentence to send."""
    out = []
    for line in clean(read("prompts/fixes.txt")).split("\n"):
        parts = line.split("|")
        if len(parts) >= 3:
            out.append(Option(clean(parts[0]), clean(parts[1]), clean("|".join(parts[2:]))))
    return out


def missing_notice(rel: str) -> str:
    return (f"BlockFrame prompt file blockframe/{rel} is missing from Reel Studio.\n\n"
            f"Copy the course files in again: {SOURCE_DIR}/prompts, cast and worlds go into "
            "reelcut/workflows/blockframe/ in the reelcut-py repo (a private repo).")


def js_round(x: float) -> int:
    return math.floor(x + 0.5)


def word_range(seconds: int) -> str:
    # Spoken at ~135-150 words a minute: 120 s -> 270-300 words, the course's number.
    return f"{js_round(seconds * 2.25)}–{js_round(seconds * 2.5)}"


def build(wf: Workflow, raw: dict[str, Any], read: Reader | None = None) -> str:
    read = read or reader(DEFAULT_DIR)
    which = pick(wf.field("which").options, clean(raw.get("which", wf.field("which").default)))
    rel = which.text  # the step's file, relative to the blockframe folder
    body = read(rel)
    if not clean(body):
        return missing_notice(rel)

    seconds = number(wf.field("length"), raw.get("length", wf.field("length").default))
    genre = pick(wf.field("genre").options, clean(raw.get("genre", "")))
    world = pick(wf.field("world").options, clean(raw.get("world", "")))
    narrator = pick(wf.field("narrator").options, clean(raw.get("narrator", wf.field("narrator").default)))
    ending = pick(wf.field("ending").options, clean(raw.get("ending", wf.field("ending").default)))
    cast_ids = ids(raw.get("cast", ""))
    cast_labels = {o.id: o.label for o in wf.field("cast").options}
    names = [cast_labels[i] for i in cast_ids if i in cast_labels]
    other = clean(raw.get("otherCast", ""))
    if other:
        names.append(other)
    script = clean(raw.get("script", ""))
    idea = clean(raw.get("idea", ""))
    extra = clean(raw.get("extra", ""))

    designs = "\n".join("  - " + s for s in (clean(read(f"cast/{i}.md")) for i in cast_ids) if s)
    world_design = clean(read(f"worlds/{world.id}.md")) if world.id else ""
    chosen = ids(raw.get("fixes", ""))
    fixes = "\n".join("- " + f.text for f in fix_options(read) if f.id in chosen)

    prefs = []
    if genre.id:
        prefs.append("genre: " + genre.label)
    if names:
        prefs.append("characters: " + ", ".join(names))
    if world.id:
        prefs.append("world: " + world.label)
    if idea:
        prefs.append("starting point: " + idea)
    if extra:
        prefs.append(extra)

    fields = {
        "KIT": KIT,
        "IDEA": idea or "[paste the hook, premise and twist of your idea]",
        "HOOK": script.split("\n")[0] if script else (idea or "[the first line of your video]"),
        "GENRE": genre.label if genre.id else "[suspense / funny / emotional]",
        "CAST": ", ".join(names) if names else "[main character's name]",
        "CAST_DESIGNS": designs,
        "WORLD": world.label if world.id else "[where it happens]",
        "WORLD_DESIGN": "  " + world_design if world_design else "",
        "LENGTH": str(seconds),
        "WORDS": word_range(seconds),
        "NARRATOR": narrator.text,
        "ENDING": ending.text,
        "MP3": clean(raw.get("mp3", "")) or "none yet",
        "SCRIPT": script or "[paste your complete voiceover script here]",
        "PREFERENCES": "; ".join(prefs) if prefs else "none, surprise me",
        "FIXES": fixes or "[say what's wrong, scene by scene]",
        "TEMPLATE": clean(read("prompts/production-template.txt")),
        "EXTRA": extra,
    }
    text = re.sub(r"\{\{([A-Z_0-9]+)\}\}", lambda m: fields.get(m.group(1), m.group(0)), body)
    return re.sub(r"\n{3,}", "\n\n", text).strip()
