"""The context pack: everything an AI needs to write a good reel spec, in one markdown file.

`reelcut context` writes .context/pack.md. AGENTS.md (and a CLAUDE.md that imports it) tell
Claude Code and Codex how to work in the workspace; they are written once and then belong to the user.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

from ..core import constants as C
from .agents import REELCUT
from .api_media import _file_item as media_item  # the Media page's per-file facts (duration, words)
from .api_media import media_files
from .lint import CAPTION_LIMIT, HASHTAG_LIMIT, MAX_SECONDS, safe_zone
from .performance import latest, load_log, suggest_slots
from .results import median_views, per_post, top_hooks
from .schedule import load_schedule
from .spec import PLATFORMS, ReelSpec, load_spec
from .workspace import atomic_write, media_dir, reel_dir, slugs

TRANSCRIPT_WORDS = 60

EXAMPLE: dict[str, Any] = {
    "version": 1,
    "title": "Pencil that never ends",
    "platform": "tiktok",
    "fps": 30,
    "clips": [
        {"file": "pencil/closeup.mp4", "start": 1.2, "end": 3.0, "zoom": 1.2, "transition": "dissolve"},
        {"file": "pencil/writing.mp4", "start": 0.0, "end": 4.5, "speed": 1.25},
        {"file": "pencil/photo.jpg", "end": 2.0, "motion": "zoom-in", "volume": 0},
    ],
    "overlays": [{"file": "logo.png", "at": 6.0, "duration": 2.0, "x": 0.8, "y": 0.15, "scale": 0.25}],
    "texts": [{"text": "This pencil\nnever ends", "at": 0.0, "duration": 2.0, "y": 0.25, "size": 90,
               "style": "plain", "entrance": "pop"}],
    "captions": {"source": "none", "style": "highlight", "y": None},
    "music": {"file": "music/upbeat.m4a", "start": 12.0, "volume": 0.3, "duck": True},
    "look": None,
    "post": {"caption": "I tested it for a month.", "hashtags": ["#pencil", "#stationery"],
             "first_comment": "Link in bio"},
}

AGENTS_MD = f"""# Reel Studio workspace

You make vertical reels here by writing JSON specs. A deterministic renderer turns each spec into an MP4;
the Reel Studio window previews, schedules and posts them.

## Every time

1. Run `{REELCUT} context` and read `.context/pack.md` fully: the spec schema, allowed values, safe zones,
   the media you can use (with transcripts) and what performed best.
2. Write `reels/<slug>/spec.json` (lowercase slug with dashes). Paths in a spec are relative to `media/`;
   clip times are source seconds, text and overlay times are reel seconds.
3. Run `{REELCUT} lint <slug>` until it reports no errors. Fix warnings unless there is a reason not to.
4. Run `{REELCUT} render <slug> --draft`, then look at frames with `{REELCUT} frame <slug> <seconds>`
   (they land in `reels/<slug>/out/`). Check the hook frame and every text.
5. Tell the user it's ready. The full render (`{REELCUT} render <slug>`) and posting happen in the window.

## Tools

- `{REELCUT} transcribe <slug|media file>`: word timestamps (needed for `captions.source = "words.json"`).
- `{REELCUT} silences <media file>`: silences and keep ranges, for tight cuts.
- `{REELCUT} log <slug> <views> --platform P`: record results when the user gives you numbers.

## Rules

- Never post, schedule or delete posts unless the user asks in this session. Don't edit `settings.json`.
- Don't touch files in `media/`; write only inside `reels/<slug>/`.
- The user's notes in `context/` (brand, voice, what works) beat general advice.
"""


def _notes(root: Path) -> str:
    files = [p for p in sorted((root / "context").glob("*.md")) if p.is_file()]
    if not files:
        return "No notes yet. The user can add brand.md, voice.md and what-works.md to context/.\n"
    return "\n".join(f"### context/{p.name}\n\n{p.read_text(encoding='utf-8', errors='replace').strip()}\n" for p in files)


def _values() -> str:
    rows = [("platform", PLATFORMS), ("look", tuple(C.FILTERS)), ("texts[].style", C.TEXT_STYLES),
            ("texts[].entrance", C.ANIMATIONS), ("captions.style", C.CAPTION_STYLES),
            ("clips[].transition", C.TRANSITIONS), ("clips[].motion", C.MOTIONS)]
    return "\n".join(f"- `{name}`: {', '.join(str(v) for v in values)}" for name, values in rows) + "\n"


def _semantics() -> str:
    transitions = ", ".join(C.TRANSITIONS)
    return (
        "- `file` paths (clips, overlays, music) are relative to `media/`, e.g. `pencil/closeup.mp4`.\n"
        "- Clip `start`/`end` are seconds in the source file; text and overlay `at`/`duration` are seconds in the reel.\n"
        "- A clip's `transition` blends that clip into the NEXT clip, so the last clip's `transition` is ignored. "
        "Leave it null for a hard cut. The two clips overlap by `transition_seconds` "
        f"({C.TRANSITION_MIN_SECONDS:g} to {C.TRANSITION_MAX_SECONDS:g} s, default {C.TRANSITION_DEFAULT_SECONDS:g}; "
        "capped at half the shorter clip), which makes the reel that much shorter.\n"
        f"- Transition names, exactly: {transitions}.\n"
        f"- Text `style`, exactly: {', '.join(C.TEXT_STYLES)}. Caption `style`, exactly: {', '.join(C.CAPTION_STYLES)}. "
        f"Text `entrance`, exactly: {', '.join(C.ANIMATIONS)}.\n"
        f"- `look` is null or exactly one of: {', '.join(C.FILTERS)}.\n"
        f"- Photo `motion` (photos only), exactly: {', '.join(C.MOTIONS)}. A photo clip plays for end minus start seconds.\n"
        "- Texts: `x` and `y` are 0-1 fractions of the frame (centre of the text). Lint estimates a line's width as "
        "0.55 x `size` per character and warns when it leaves the platform safe zone, so keep lines short and use `\\n` "
        "to break them.\n"
        f"- Photo clips may show for at most {C.MAX_PHOTO_SECONDS:g} s (end minus start).\n"
        "- Overlays: `at`/`duration` are reel seconds, `x`/`y` the centre as 0-1 fractions, `scale` 0.1-1 of the frame "
        "width; `start` (source seconds) only matters for video overlays.\n"
        "- `music.volume` is 0-2 (default 0.35); `music.start` is song seconds; `duck` lowers it under speech.\n"
        "- Captions: `captions.source = \"words.json\"` reads `reels/<slug>/words.json` (not the media sidecar). Make it "
        f"with `{REELCUT} transcribe <slug>` AFTER spec.json exists, and re-run it whenever the clips change. "
        "Until it exists lint reports an error, so the example uses `\"none\"`.\n"
        "- `volume` 0 mutes a clip's own sound; any value above 0 plays it at full volume.\n"
    )


def _platforms() -> str:
    lines = ["Safe zone = the box (pixels on the 1080x1920 frame) where text stays clear of each app's buttons.",
             "", "| platform | max length | caption + hashtags | hashtags | safe zone left, top, right, bottom |",
             "| --- | --- | --- | --- | --- |"]
    for p in PLATFORMS:
        level_limit = HASHTAG_LIMIT.get(p)
        tags = f"{level_limit[1]} ({level_limit[0]} above)" if level_limit else "no limit"
        lines.append(f"| {p} | {MAX_SECONDS[p]:g} s | {CAPTION_LIMIT[p]} | {tags} | {', '.join(map(str, safe_zone(p)))} |")
    return "\n".join(lines) + "\n"


def _media(root: Path) -> str:
    files = media_files(root)
    where = f"The media folder (`media/` in this pack) is `{media_dir(root)}`: spec `file` paths are relative to it.\n"
    if not files:
        return where + "\nIt is empty: ask the user to add clips, music and images.\n"
    lines = [where, "| file | kind | length | size | words |", "| --- | --- | --- | --- | --- |"]
    transcripts = []
    for p in files:
        item = media_item(root, p)
        length = f"{item['duration']:.1f} s" if item["duration"] else ""
        size = f"{item['width']}x{item['height']}" if item["width"] else ""
        words = item["words"]["count"] if item["words"] else ""
        lines.append(f"| {item['rel']} | {item['kind']} | {length} | {size} | {words} |")
        if item["words"] and item["words"]["count"]:
            preview = " ".join(item["words"]["preview"].split()[:TRANSCRIPT_WORDS])
            transcripts.append(f"- `{item['rel']}`: {preview}")
    out = "\n".join(lines) + "\n"
    if transcripts:
        out += ("\nTranscript starts (full word timings are in `<file>.words.json`, source seconds):\n\n"
                + "\n".join(transcripts) + "\n")
    return out


def _performance(root: Path) -> str:
    posts = latest(load_log(root))
    times, source = suggest_slots(root)
    best = f"Best posting times: {', '.join(times)}{' (from results)' if source == 'performance' else ' (defaults)'}.\n"
    if not posts:
        return "Nothing logged yet.\n\n" + best
    out = ["Top hooks:", ""]
    out += [f"- {h['views']:,} views: {h['hook']} ({h['slug']}, {h['platform']})" for h in top_hooks(posts)]
    med = median_views(posts)
    out += ["", f"Median: {med:,.0f} views." if med is not None else "Verdicts start at 3 logged posts.", ""]
    out += [f"- {r['slug']} on {r['platform']}: {r['views']:,} views" + (f", {r['verdict']}" if r["verdict"] else "")
            for r in per_post(posts)]
    return "\n".join(out) + "\n\n" + best


def _reels(root: Path) -> str:
    names = slugs(root)
    if not names:
        return "No reels yet.\n"
    try:
        schedule = load_schedule(root) if (root / "schedule.json").exists() else []
    except (ValueError, OSError):
        schedule = []  # a broken schedule.json must not stop the pack
    lines = ["| slug | title | platform | status |", "| --- | --- | --- | --- |"]
    for slug in names:
        try:
            spec = load_spec(reel_dir(root, slug) / "spec.json")
            title, platform = spec.title, spec.platform
        except (OSError, ValueError):
            title, platform = "(broken spec)", ""
        states = {e.status for e in schedule if e.slug == slug}
        status = "posted" if "posted" in states else "scheduled" if states & {"planned", "queued"} else (
            "rendered" if (reel_dir(root, slug) / "out/reel.mp4").is_file() else "draft")
        lines.append(f"| {slug} | {title} | {platform} | {status} |")
    return "\n".join(lines) + "\n"


def build_pack(root: Path) -> str:
    schema = json.dumps(ReelSpec.model_json_schema(), indent=1)
    sections = [
        "# Reel Studio context pack\n\nGenerated by `reelcut context`. Read it all before writing a spec.\n",
        f"## How to work\n\n- Write `reels/<slug>/spec.json`.\n- `{REELCUT} lint <slug>` until there are no errors.\n"
        f"- `{REELCUT} render <slug> --draft`, then `{REELCUT} frame <slug> <seconds>` to look.\n"
        f"- `{REELCUT} transcribe <slug>` before using `captions.source = \"words.json\"`.\n",
        "## Your notes\n\n" + _notes(root),
        f"## Reel spec JSON schema\n\n```json\n{schema}\n```\n",
        f"## Example spec\n\n```json\n{json.dumps(EXAMPLE, indent=2)}\n```\n",
        "## Allowed values\n\n" + _values(),
        "## What the fields mean\n\n" + _semantics(),
        "## Platforms: safe zones and limits\n\n" + _platforms(),
        "## Media\n\n" + _media(root),
        "## What performed\n\n" + _performance(root),
        "## Existing reels\n\n" + _reels(root),
    ]
    return "\n".join(sections)


def write_pack(root: Path) -> Path:
    path = root / ".context" / "pack.md"
    atomic_write(path, build_pack(root))
    return path


def ensure_agents_md(root: Path) -> list[Path]:
    wrote = []
    for name, text in (("AGENTS.md", AGENTS_MD), ("CLAUDE.md", "@AGENTS.md\n")):
        path = root / name
        if not os.path.lexists(path):
            atomic_write(path, text)
            wrote.append(path)
    return wrote
