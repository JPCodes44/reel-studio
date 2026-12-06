import json
import shutil
import subprocess
from pathlib import Path

import pytest

from reelcut.workflows import blockframe, engine
from reelcut.workflows.engine import Field, Option, Workflow, WorkflowError

FOLDER = Path(engine.__file__).parent
OLD_APP = Path("/home/jp/reelcut/src")  # read only: the original cards, for byte-for-byte parity
RUNNER = Path(__file__).parent / "js/run_workflow.mjs"
NODE = shutil.which("node")


def wf(template, fields=(), computed=None):
    return Workflow(id="t", title="T", description="", fields=tuple(fields), template=template,
                    computed=computed or {})


def test_the_three_cards_load_in_order():
    cards = engine.load_all(FOLDER)
    assert [c.id for c in cards] == ["viral", "town", "blockframe"]
    viral = cards[0]
    assert viral.builder == "template" and not viral.template.endswith("\n")
    assert viral.computed == {"words": "round(length * 4.2)", "fps_ratio": "round(fps / 24 * 10) / 10"}
    assert cards[2].builder == "blockframe"
    for card in cards[:2]:
        assert engine.fill(card, {}).strip()  # defaults fill without errors


def test_variables_and_blocks():
    color = Field("color", "Color", "select", default="r",
                  options=(Option("r", "Red", "warm"), Option("", "None", "")))
    t = wf('{{name}}|{{color}}|{{color.text}}|{{#if name}}yes{{else}}no{{/if}}|{{#eq color "r"}}R{{/eq}}'
           '{{#if color}}C{{else}}-{{/if}}', [Field("name", "Name"), color])
    assert engine.fill(t, {"name": "  Ann  "}) == "Ann|Red|warm|yes|RC"
    assert engine.fill(t, {"name": "", "color": ""}) == "|None||no|-"
    assert engine.fill(t, {"color": "nope"}) == "|Red|warm|no|RC"  # unknown option: the first one


def test_numbers_follow_parse_int_and_fall_back():
    f = Field("n", "N", "number", default=60, min=15, max=180)
    assert [engine.number(f, x) for x in ("90", " 45s", "abc", "500", "", None, 30.9)] == [90, 45, 60, 60, 60, 60, 30]


def test_computed_values_round_like_javascript():
    t = wf("{{words}} {{ratio}}", [Field("length", "L", "number", default=60), Field("fps", "F", "number", default=30)],
           {"words": "round(length * 4.2)", "ratio": "round(fps / 24 * 10) / 10"})
    assert engine.fill(t, {}) == "252 1.3"
    assert engine.fill(t, {"length": "15", "fps": "24"}) == "63 1"
    assert engine.js_round(2.5) == 3 and engine.js_round(-2.5) == -2
    for bad in ("__import__('os')", "length ** 2", "fps / 0", "nope + 1", "round(1, 2)"):
        with pytest.raises(WorkflowError):
            engine.evaluate(bad, {"length": 1, "fps": 0})


def test_multi_values():
    t = wf("{{tags}}", [Field("tags", "Tags", "multi")])
    assert engine.fill(t, {"tags": ["a", " b ", ""]}) == "a,b"
    assert engine.fill(t, {"tags": "a, b"}) == "a,b"


@pytest.mark.parametrize("template,match", [
    ("{{#if x}}open", "never closed"), ("{{else}}", "without an open block"), ("{{/if}}", "doesn't close"),
    ("{{#eq x}}a{{/eq}}", "needs a quoted value"), ("{{x y}}", "unknown template tag"),
])
def test_template_errors(template, match):
    with pytest.raises(WorkflowError, match=match):
        engine.parse(template)


def test_unknown_names_and_bad_attributes():
    with pytest.raises(WorkflowError, match="not a field"):
        engine.fill(wf("{{missing}}"), {})
    with pytest.raises(WorkflowError, match="not a select field"):
        engine.fill(wf("{{name.text}}", [Field("name", "Name")]), {})


def test_bad_definitions(tmp_path):
    (tmp_path / "a.toml").write_text('id = "a"\ntitle = "A"\n[[fields]]\nid = "x"\nkind = "dropdown"\n')
    with pytest.raises(WorkflowError, match="kind must be one of"):
        engine.load(tmp_path / "a.toml")
    (tmp_path / "a.toml").write_text('id = "a"\ntitle = "A"\n[[fields]]\nid = "x"\nkind = "select"\n')
    with pytest.raises(WorkflowError, match="a select needs options"):
        engine.load(tmp_path / "a.toml")
    (tmp_path / "a.toml").write_text('id = "a"\ntitle = "A"\ntemplate = "a.txt"\n')
    (tmp_path / "a.txt").write_text("{{#if x}}\n")
    with pytest.raises(WorkflowError, match="never closed"):
        engine.load(tmp_path / "a.toml")
    (tmp_path / "a.toml").write_text('title = "no id"\n')
    with pytest.raises(WorkflowError, match="a.toml"):
        engine.load(tmp_path / "a.toml")


def test_a_new_card_needs_no_code(tmp_path):
    (tmp_path / "hello.toml").write_text('id = "hello"\ntitle = "Hello"\ntemplate = "hello.txt"\n'
                                         '[[fields]]\nid = "who"\nlabel = "Who"\ndefault = "world"\n')
    (tmp_path / "hello.txt").write_text("Hello, {{who}}!\n")
    (card,) = engine.load_all(tmp_path)
    assert engine.fill(card, {}) == "Hello, world!"
    assert card.as_dict()["fields"][0] == {"id": "who", "label": "Who", "kind": "text", "default": "world",
                                           "placeholder": "", "min": None, "max": None, "options": []}


def run_js(file, fn, values, folder=None):
    args = [NODE, str(RUNNER), str(OLD_APP / file), fn, json.dumps(values)] + ([str(folder)] if folder else [])
    return subprocess.run(args, capture_output=True, text=True, check=True, timeout=30).stdout


needs_old_app = pytest.mark.skipif(not NODE or not (OLD_APP / "ViralRobloxWorkflow.js").is_file(),
                                   reason="needs node and the old app's workflow JS")

VIRAL_CASES = [
    {},
    {"fps": "30", "length": "90", "voice": "rant", "plug": "textink", "storyType": "comedy", "endingType": "open",
     "rule": "In this world, words are money.", "cast": "Finn", "stakes": "midnight", "motif": "blinks",
     "ending": "last line", "avoid": "violence", "extra": "SCRIPT\nline 2", "narrator": "third"},
    {"fps": "abc", "length": "500", "plug": "custom", "plugText": "my app"},
    {"fps": "24", "length": "45s", "plug": "custom", "narrator": "nope", "storyType": "justice"},
]


@needs_old_app
@pytest.mark.parametrize("values", VIRAL_CASES)
def test_viral_matches_the_old_app(values):
    card = {c.id: c for c in engine.load_all(FOLDER)}["viral"]
    assert engine.fill(card, values) == run_js("ViralRobloxWorkflow.js", "viralPrompt", values)


@needs_old_app
@pytest.mark.parametrize("values", [{}, {"story": "  A story\nwith lines  "}])
def test_town_matches_the_old_app(values):
    card = {c.id: c for c in engine.load_all(FOLDER)}["town"]
    assert engine.fill(card, values) == run_js("TownWorkflow.js", "townPrompt", values)


@pytest.fixture
def fake_course(tmp_path):
    """Made-up stand-ins for the course files (the real text is never used in tests)."""
    body = ("Make {{IDEA}} in {{KIT}}.\nHook: {{HOOK}}\nGenre {{GENRE}} cast {{CAST}}\n{{CAST_DESIGNS}}\n"
            "World {{WORLD}}\n{{WORLD_DESIGN}}\n\n\n\nLen {{LENGTH}} words {{WORDS}} narr {{NARRATOR}} end {{ENDING}} "
            "mp3 {{MP3}}\n{{SCRIPT}}\nPrefs {{PREFERENCES}}\nFix {{FIXES}}\n{{TEMPLATE}}\n{{EXTRA}} {{UNKNOWN}}\n")
    files = {"prompts/make-video.md": body, "prompts/fix-scene.md": body, "prompts/production-template.txt": "TEMPLATE BODY\n",
             "prompts/fixes.txt": "a|Arms|Fix the arms.\nb|Light|Fix | the light.\nbad line\n",
             "cast/jake.md": "Jake design\n", "cast/mia.md": "Mia design\n", "worlds/candyland.md": "Candy world\n"}
    for rel, text in files.items():
        (tmp_path / rel).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / rel).write_text(text)
    return tmp_path


def blockframe_card():
    return {c.id: c for c in engine.load_all(FOLDER)}["blockframe"]


FULL = {"which": "fix", "fixes": "b,a", "cast": "jake,mia,robot", "otherCast": "Grandpa", "world": "candyland",
        "genre": "comedy", "length": "90", "narrator": "second", "ending": "cliffhanger", "mp3": "/x.mp3",
        "script": "First line\nsecond", "idea": "an idea", "extra": "more"}


def test_blockframe_fills_the_course_file(fake_course):
    text = blockframe.build(blockframe_card(), FULL, blockframe.reader(fake_course))
    assert text.startswith("Make an idea in ~/tools/BlockFrame_Starter_Kit.\nHook: First line\n")
    assert "Genre Comedy cast Jake, Mia, Robot Buddy, Grandpa\n  - Jake design\n  - Mia design\nWorld Candyland\n  Candy world" in text
    assert "Len 90 words 203–225 narr second person" in text and "mp3 /x.mp3" in text
    assert "Prefs genre: Comedy; characters: Jake, Mia, Robot Buddy, Grandpa; world: Candyland; starting point: an idea; more" in text
    assert "Fix - Fix the arms.\n- Fix | the light.\nTEMPLATE BODY" in text
    assert "{{UNKNOWN}}" in text and "\n\n\n" not in text


def test_blockframe_defaults_and_fix_options(fake_course):
    read = blockframe.reader(fake_course)
    text = blockframe.build(blockframe_card(), {"length": "9999"}, read)  # the default step: make the video
    assert "Len 120 words 270–300" in text and "Prefs none, surprise me" in text
    assert [(o.id, o.label) for o in blockframe.fix_options(read)] == [("a", "Arms"), ("b", "Light")]
    assert read("../outside.txt") == ""


def test_blockframe_missing_file_notice(tmp_path):
    text = blockframe.build(blockframe_card(), {"which": "ideas"}, blockframe.reader(tmp_path))
    assert text.startswith("BlockFrame prompt file blockframe/prompts/story-ideas.md is missing")


@needs_old_app
@pytest.mark.parametrize("values", [{"which": "video"}, FULL, {"length": "9999", "world": "city", "which": "video"}])
def test_blockframe_matches_the_old_app(fake_course, values):
    want = run_js("BlockFrameWorkflow.js", "blockframePrompt", values, fake_course)
    assert blockframe.build(blockframe_card(), values, blockframe.reader(fake_course)) == want


def test_the_course_files_are_in_the_package():
    """Task 14 copies them from ~/.claude/skills/blockframe-video/ (private repo only)."""
    card = blockframe_card()
    for option in card.field("which").options:
        assert (blockframe.DEFAULT_DIR / option.text).is_file(), option.text
    for option in card.field("cast").options:
        assert (blockframe.DEFAULT_DIR / f"cast/{option.id}.md").is_file(), option.id
    for option in card.field("world").options:
        if option.id:
            assert (blockframe.DEFAULT_DIR / f"worlds/{option.id}.md").is_file(), option.id
    assert blockframe.fix_options(blockframe.reader(blockframe.DEFAULT_DIR))
    assert not blockframe.build(card, {}).startswith("BlockFrame prompt file")
