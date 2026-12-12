import json
import shutil

from reelcut.cli import main
from reelcut.studio import context
from reelcut.studio.agents import REELCUT
from reelcut.studio.performance import LogEntry, append
from reelcut.studio.schedule import ScheduleEntry, save_schedule
from reelcut.studio.spec import ReelSpec, save_spec


def test_the_example_is_a_valid_spec():
    spec = ReelSpec.model_validate(context.EXAMPLE)
    assert spec.clips and spec.texts and spec.captions.source == "none"


def test_pack_on_an_empty_workspace(studio):
    pack = context.build_pack(studio)
    for heading in ("# Reel Studio context pack", "## How to work", "## Your notes", "## Reel spec JSON schema",
                    "## Example spec", "## Allowed values", "## Platforms: safe zones and limits", "## Media",
                    "## What performed", "## Existing reels"):
        assert heading in pack, heading
    assert f"`{REELCUT} lint <slug>`" in pack
    assert "No notes yet" in pack and "It is empty: ask the user" in pack and "Nothing logged yet" in pack
    schema = pack.split("## Reel spec JSON schema", 1)[1].split("```json", 1)[1].split("```", 1)[0]
    assert "clips" in json.loads(schema)["properties"]
    assert "| tiktok | 600 s | 2200 |" in pack


def test_pack_with_notes_media_results_and_reels(studio, media):
    (studio / "context/brand.md").write_text("We sell pencils. Keep it playful.\n")
    shutil.copy(media["landscape"], studio / "media/landscape.mp4")
    shutil.copy(media["song"], studio / "media/song.m4a")
    (studio / "media/landscape.mp4.words.json").write_text(json.dumps(
        {"version": 1, "words": [{"text": w, "start": i * 0.3, "end": i * 0.3 + 0.2}
                                 for i, w in enumerate("this pencil writes forever".split())]}))
    folder = studio / "reels/pencil-reel"
    folder.mkdir(parents=True)
    save_spec(folder, ReelSpec(title="Pencil reel", platform="tiktok"), revision=False)
    save_schedule(studio, [ScheduleEntry(slug="pencil-reel", platforms=["tiktok"], when="2026-12-01T19:00", status="posted")])
    for slug, views, hook in (("pencil-reel", 9000, "This pencil never ends"), ("b", 1000, "Meh"), ("c", 800, "")):
        append(studio, LogEntry(slug=slug, platform="tiktok", views=views, date="2026-12-06", hook=hook))
    pack = context.build_pack(studio)
    assert "### context/brand.md" in pack and "We sell pencils" in pack
    assert "| landscape.mp4 | video | 4.0 s |" in pack and "this pencil writes forever" in pack
    assert "| song.m4a | audio |" in pack
    media_section = pack.split("## Media", 1)[1].split("\n## ", 1)[0]
    assert "landscape.mp4.words.json" not in media_section  # sidecars are not listed as media
    assert "9,000 views: This pencil never ends" in pack and "winner" in pack
    assert "| pencil-reel | Pencil reel | tiktok | posted |" in pack


def test_write_pack_and_agents_md(studio):
    path = context.write_pack(studio)
    assert path == studio / ".context/pack.md" and path.read_text().startswith("# Reel Studio context pack")
    wrote = context.ensure_agents_md(studio)
    assert wrote == [studio / "AGENTS.md", studio / "CLAUDE.md"]
    agents_md = (studio / "AGENTS.md").read_text()
    assert REELCUT in agents_md and ".context/pack.md" in agents_md and "never post" in agents_md.lower()
    assert (studio / "CLAUDE.md").read_text() == "@AGENTS.md\n"
    (studio / "AGENTS.md").write_text("mine")
    assert context.ensure_agents_md(studio) == []
    assert (studio / "AGENTS.md").read_text() == "mine"  # the user's edits are kept


def test_context_command(studio, capsys):
    assert main(["context"]) == 0
    assert capsys.readouterr().out.strip() == str(studio / ".context/pack.md")
    assert (studio / "AGENTS.md").is_file()


def test_pack_states_the_spec_semantics_from_the_constants(studio):
    from reelcut.core import constants as C

    pack = context.build_pack(studio)
    section = pack.split("## What the fields mean", 1)[1].split("\n## ", 1)[0]
    assert "relative to `media/`" in section
    assert "blends that clip into the NEXT clip" in section and "last clip's `transition` is ignored" in section
    for names in (C.TRANSITIONS, C.TEXT_STYLES, C.CAPTION_STYLES, C.ANIMATIONS, C.FILTERS, C.MOTIONS):
        for name in names:
            assert name in section, name


def test_the_example_lints_clean(studio):
    import os

    from reelcut.media import MediaInfo
    from reelcut.studio.lint import lint

    def probe(path):
        ext = os.path.splitext(path)[1]
        kind = dict(duration=30.0, width=1080, height=1920, has_video=True, has_audio=True, still=False)
        if ext in (".jpg", ".png"):
            kind.update(duration=0.04, has_audio=False, still=True)
        if ext == ".m4a":
            kind.update(width=0, height=0, has_video=False)
        return MediaInfo(path=path, video_codec="h264", audio_codec="aac", sample_rate=48000, channels=2, **kind)

    spec = ReelSpec.model_validate(context.EXAMPLE)
    files = [c.file for c in spec.clips] + [o.file for o in spec.overlays] + [spec.music.file]
    for rel in files:
        path = studio / "media" / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b"x")
    (studio / "reels/pencil").mkdir(parents=True)
    assert lint(spec, studio, "pencil", probe=probe) == []


def test_a_broken_schedule_and_a_binary_note_do_not_stop_the_pack(studio):
    (studio / "schedule.json").write_text("{not json")
    (studio / "context/notes.md").write_bytes(b"caf\xe9 \xff\xfe notes")
    (studio / "context/dir.md").mkdir()
    folder = studio / "reels/pencil-reel"
    folder.mkdir(parents=True)
    save_spec(folder, ReelSpec(title="Pencil reel"), revision=False)
    pack = context.build_pack(studio)
    assert "| pencil-reel | Pencil reel |" in pack and "notes" in pack
