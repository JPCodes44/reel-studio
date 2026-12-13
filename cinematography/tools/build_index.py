#!/usr/bin/env python3
"""Rebuild cinematography/index/*.md from the front matter and technique tables of
directors/*.md and scene-breakdowns/*.md. Run after adding or editing any of them:

    python3 cinematography/tools/build_index.py
"""
from __future__ import annotations

import re
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
IDX = ROOT / "index"
REGIONS = ["north-america", "latin-america", "europe", "japan", "east-asia", "south-asia",
           "southeast-asia", "middle-east", "africa", "oceania"]


def front(text: str) -> dict[str, str]:
    m = re.match(r"---\n(.*?)\n---", text, re.S)
    out = {}
    for line in (m.group(1).splitlines() if m else []):
        if ":" in line:
            k, v = line.split(":", 1)
            out[k.strip()] = v.strip()
    return out


def split(v: str) -> list[str]:
    return [t.strip().lower() for t in re.split(r"[,;]", v or "") if t.strip() and t.strip().lower() not in ("empty", "none", "-")]


def tag_groups() -> dict[str, list[str]]:
    groups = {}
    for line in (IDX / "tags.md").read_text().splitlines():
        m = re.match(r"- \*\*(.+?):\*\* (.+)", line)
        if m:
            groups[m.group(1)] = [t.strip() for t in m.group(2).split(",")]
    return groups


def one_line(text: str) -> str:
    m = re.search(r"\*\*In one line:\*\*\s*(.+)", text) or re.search(r"\*\*Why it works[^*]*\*\*\s*(.*)", text)
    return (m.group(1).strip() if m else "").replace("|", "/")


def technique_rows(text: str) -> list[tuple[str, str]]:
    m = re.search(r"## Signature techniques\n(.*?)(\n## |\Z)", text, re.S)
    rows = []
    for line in (m.group(1).splitlines() if m else []):
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if len(cells) >= 4 and not set(cells[0]) <= set("-: ") and cells[0].lower() != "technique":
            rows.append((cells[0].replace("**", ""), cells[3].replace("|", "/")))
    return rows


def load(folder: str) -> list[dict]:
    items = []
    for p in sorted((ROOT / folder).glob("*.md")):
        if p.name.startswith("_"):
            continue
        t = p.read_text(encoding="utf-8")
        f = front(t)
        f["path"] = f"{folder}/{p.name}"
        f["title"] = f.get("name") or f.get("title") or p.stem
        f["line"] = one_line(t)
        f["rows"] = technique_rows(t)
        items.append(f)
    return items


def link(item: dict, up: str = "../") -> str:
    return f"[{item['title']}]({up}{item['path']})"


def write(name: str, body: str) -> None:
    (IDX / name).write_text(body.rstrip() + "\n", encoding="utf-8")


def main() -> None:
    dirs, scenes = load("directors"), load("scene-breakdowns")
    everything = dirs + scenes
    groups = tag_groups()
    known = {t for ts in groups.values() for t in ts}

    # by-director
    rows = ["| Director | Country | Era | Style in one line |", "|---|---|---|---|"]
    rows += [f"| {link(d)} | {d.get('country','')} | {d.get('era','')} | {d['line']} |" for d in sorted(dirs, key=lambda d: d['title'])]
    write("by-director.md", "# Directors and cinematographers A–Z\n\n" + "\n".join(rows))

    # by-region
    out = ["# Directors by region\n"]
    by_region = defaultdict(list)
    for d in dirs:
        by_region[d.get("region", "other").split()[0].strip(",")].append(d)
    for r in REGIONS + sorted(set(by_region) - set(REGIONS)):
        if by_region.get(r):
            out.append(f"\n## {r}\n")
            out += [f"- {link(d)} ({d.get('country','')}, {d.get('era','')}): {d['line']}" for d in sorted(by_region[r], key=lambda d: d['title'])]
    write("by-region.md", "\n".join(out))

    # by-technique and by-mood (tags)
    tagged = defaultdict(list)
    for it in everything:
        for t in split(it.get("tags", "")) + split(it.get("new-tags", "")):
            tagged[t].append(it)
    out = ["# Index by technique tag\n", "Tags come from `index/tags.md`. Directors first, then scene breakdowns.\n"]
    for g, ts in groups.items():
        if g == "mood":
            continue
        out.append(f"\n## {g}\n")
        for t in ts:
            if tagged.get(t):
                out.append(f"- **{t}:** " + ", ".join(link(i) for i in tagged[t]))
    extra = sorted(t for t in tagged if t not in known)
    shared = [t for t in extra if len(tagged[t]) > 1]
    if shared:
        out.append("\n## other shared tags\n")
        out += [f"- **{t}:** " + ", ".join(link(i) for i in tagged[t]) for t in shared]
    out.append("\nOne-off tags used by a single file are in [other-tags.md](other-tags.md).")
    write("by-technique.md", "\n".join(out))
    write("other-tags.md", "# One-off tags\n\nTags only one file uses, A–Z.\n\n" + "\n".join(
        f"- **{t}:** {link(tagged[t][0])}" for t in extra if len(tagged[t]) == 1))

    # by-topic: core notes plus the people strongest in each tag group
    topic_files = {"camera-move": ["camera/movement.md", "camera/rigs-and-support.md", "shots/high-impact-shots.md"],
                   "framing": ["shots/shot-sizes.md", "shots/angles.md", "composition/framing-and-depth.md", "composition/continuity-rules.md", "composition/vertical-9x16.md", "camera/lenses.md"],
                   "light-colour": ["lighting/fundamentals.md", "lighting/looks-by-mood.md", "lighting/color-temperature.md", "color/grading-and-looks.md", "camera/settings-and-exposure.md"],
                   "edit": ["editing/pacing-and-cuts.md"], "sound": ["sound/audio.md"],
                   "mood": ["lighting/looks-by-mood.md"], "form": ["ai-video/prompting-cinematography.md", "camera/bodies-and-formats.md"]}
    out = ["# Index by topic\n", "Each topic: the core notes to read, then the directors and scenes that lean on it most (by how many of the topic's tags they carry).\n"]
    for g, ts in groups.items():
        score = sorted(((sum(t in split(i.get("tags", "")) for t in ts), i) for i in everything), key=lambda x: (-x[0], x[1]["title"]))
        out.append(f"\n## {g}\n\n**Notes:** " + ", ".join(f"[{f}](../{f})" for f in topic_files.get(g, [])) + "\n")
        out += [f"- {link(i)} ({n} tags): {i['line']}" for n, i in score[:12] if n]
    write("by-topic.md", "\n".join(out))

    # keywords A–Z over the core notes
    core = ["scenes", "shots", "camera", "composition", "lighting", "color", "editing", "sound", "ai-video", "workflow"]
    kw = defaultdict(set)
    for folder in core:
        for p in sorted((ROOT / folder).glob("*.md")):
            for line in p.read_text(encoding="utf-8").splitlines():
                for m in re.finditer(r"^(?:\s*(?:[-*]|\d+\.)\s+|\|\s*)\*\*([^*]{2,48}?)[:.]?\*\*", line):
                    term = m.group(1).strip().rstrip(":.")
                    if not re.match(r"^(see also|ai video|why|how|rules?|goal|hero shots|example)$", term, re.I):
                        kw[term.lower()].add(f"{folder}/{p.name}")
    out = ["# Keywords A–Z (core notes)\n", "Every bolded term in the scene and technique notes, and where it appears.\n"]
    out += [f"- **{k}:** " + ", ".join(f"[{f}](../{f})" for f in sorted(v)) for k, v in sorted(kw.items())]
    write("keywords-a-z.md", "\n".join(out))
    out = ["# Index by mood\n"]
    for t in groups.get("mood", []):
        if tagged.get(t):
            out.append(f"\n## {t}\n")
            out += [f"- {link(i)}: {i['line']}" for i in tagged[t]]
    write("by-mood.md", "\n".join(out))

    # by-scene
    out = ["# Index by scene type\n", "For each scene file, the directors and famous scenes worth studying for it.\n"]
    by_scene = defaultdict(list)
    for it in everything:
        for s in split(it.get("scenes", "")):
            by_scene[s].append(it)
    for p in sorted((ROOT / "scenes").glob("*.md")):
        out.append(f"\n## [{p.stem}](../scenes/{p.name})\n")
        its = by_scene.get(p.stem, [])
        out += [f"- {link(i)}: {i['line']}" for i in its] or ["- (none tagged yet)"]
    write("by-scene.md", "\n".join(out))
    # put the same list at the end of each scene file, between markers
    for p in sorted((ROOT / "scenes").glob("*.md")):
        t = p.read_text(encoding="utf-8")
        t = re.sub(r"\n*<!-- directors:start -->.*?<!-- directors:end -->\n?", "\n", t, flags=re.S).rstrip()
        its = by_scene.get(p.stem, [])
        dl = [f"- {link(i)}: {i['line']}" for i in its if i["path"].startswith("directors/")]
        sl = [f"- {link(i)}: {i['line']}" for i in its if i["path"].startswith("scene-breakdowns/")]
        block = ["<!-- directors:start -->", "## Directors and famous scenes to study", "", "_Generated by tools/build_index.py._", ""]
        if sl:
            block += ["**Scene breakdowns (with 9:16 shot lists):**", *sl, ""]
        block += ["**Directors:**", *(dl or ["- (none tagged yet)"]), "<!-- directors:end -->"]
        p.write_text(t + "\n\n" + "\n".join(block) + "\n", encoding="utf-8")

    # techniques A–Z
    rows = []
    for d in dirs:
        rows += [(name, d, where) for name, where in d["rows"]]
    out = ["# Every signature technique A–Z\n", "| Technique | Who | Where |", "|---|---|---|"]
    out += [f"| {n} | {link(d)} | {w} |" for n, d, w in sorted(rows, key=lambda r: r[0].lower())]
    write("techniques-a-z.md", "\n".join(out))

    # films
    films = []
    for d in dirs:
        films += [(f.strip(), d) for f in re.split(r";", d.get("films-studied", "")) if f.strip()]
    films += [(s["title"], s) for s in scenes]
    out = ["# Films and scenes studied\n"] + [f"- {f} — {link(d)}" for f, d in sorted(films, key=lambda x: x[0].lower())]
    write("films.md", "\n".join(out))

    write("README.md", f"""# Indexes

Built by `tools/build_index.py` from {len(dirs)} director files and {len(scenes)} scene breakdowns. Don't edit by hand; rerun the script.

| Index | Use when |
|---|---|
| [by-scene.md](by-scene.md) | You know the scene type (race, reveal, sad moment…) and want directors and famous scenes for it |
| [by-topic.md](by-topic.md) | You want a whole topic (camera moves, framing, light and colour, editing, sound, mood, form): the notes plus the directors strongest in it |
| [keywords-a-z.md](keywords-a-z.md) | You remember a term (ND, 180° rule, J-cut, negative fill…) and want the note it's in |
| [by-technique.md](by-technique.md) | You want a technique (long take, dolly zoom, neon, slow motion…) and who's known for it |
| [by-mood.md](by-mood.md) | You want a feeling (dread, awe, comedy, nostalgia…) |
| [techniques-a-z.md](techniques-a-z.md) | Every signature technique from every director, alphabetical, with the film it's from |
| [by-director.md](by-director.md) | A–Z of directors and cinematographers with their style in one line |
| [by-region.md](by-region.md) | Directors grouped by part of the world |
| [films.md](films.md) | Every film and scene analysed |
| [other-tags.md](other-tags.md) | One-off tags only one file uses |
| [tags.md](tags.md) | The tag vocabulary |
""")
    print(f"indexed {len(dirs)} directors, {len(scenes)} breakdowns, {len(rows)} techniques, {len(tagged)} tags")


if __name__ == "__main__":
    main()
