import json
from pathlib import Path

import pytest
from pydantic import ValidationError

from reelcut.studio import workspace
from reelcut.studio.spec import ReelSpec, caption_text, dump_spec, load_spec, new_reel, revisions, save_spec, skeleton

FULL = {
    "version": 1, "title": "Morning routine", "platform": "tiktok", "fps": 30,
    "clips": [
        {"file": "clips/a.mp4", "start": 0.5, "end": 3.0, "speed": 1.0, "zoom": 1.2, "pan_x": 0.0, "pan_y": -0.2,
         "motion": "none", "transition": "dissolve", "transition_seconds": 0.5, "volume": 1.0},
        {"file": "photo.png", "start": 0.0, "end": 2.0, "speed": 1.0, "zoom": 1.0, "pan_x": 0.0, "pan_y": 0.0,
         "motion": "zoom-in", "transition": None, "transition_seconds": 0.5, "volume": 0.0},
    ],
    "overlays": [{"file": "clips/b.mp4", "at": 1.0, "duration": 1.5, "start": 0.0, "x": 0.7, "y": 0.3, "scale": 0.4}],
    "texts": [{"text": "Wait for it", "at": 0.0, "duration": 2.0, "x": 0.5, "y": 0.2, "size": 96, "style": "plain",
               "color": "#FFEE00", "entrance": "pop"}],
    "captions": {"source": "words.json", "style": "highlight", "y": None},
    "music": {"file": "song.m4a", "start": 2.0, "volume": 0.35, "duck": True},
    "look": "punch",
    "post": {"caption": "My routine", "hashtags": ["#morning", "#routine"], "first_comment": None},
}


def test_home_follows_reelcut_home(tmp_path, monkeypatch):
    monkeypatch.setenv("REELCUT_HOME", str(tmp_path / "ws"))
    assert workspace.home() == (tmp_path / "ws").resolve()


def test_home_defaults_to_reelstudio(monkeypatch):
    monkeypatch.delenv("REELCUT_HOME")
    assert workspace.home() == (Path.home() / "ReelStudio").resolve()  # computed only, never created here


def test_tests_never_use_the_real_workspace(studio):
    assert studio != (Path.home() / "ReelStudio").resolve()
    assert "studio-home" in str(studio)


def test_ensure_makes_the_folders(studio):
    for name in ("context", "media", "reels", "performance", ".context"):
        assert (studio / name).is_dir()


@pytest.mark.parametrize("bad", ["", "Has-Caps", "../x", "a/b", "-lead", "x" * 65, None, "sp ace"])
def test_bad_slugs_are_refused(bad):
    with pytest.raises(workspace.WorkspaceError):
        workspace.check_slug(bad)


def test_good_slug():
    assert workspace.check_slug("morning-routine-2") == "morning-routine-2"


def test_media_path_stays_inside_media(studio):
    assert workspace.media_path(studio, "clips/a.mp4") == (studio / "media/clips/a.mp4").resolve()
    for bad in ["../settings.json", "/etc/passwd", "", "clips/../../x"]:
        with pytest.raises(workspace.WorkspaceError):
            workspace.media_path(studio, bad)


def test_atomic_write_sets_mode(tmp_path):
    p = tmp_path / "deep/s.json"
    workspace.atomic_write(p, "{}", mode=0o600)
    assert p.read_text() == "{}"
    assert p.stat().st_mode & 0o777 == 0o600
    assert [x.name for x in p.parent.iterdir()] == ["s.json"]


def test_full_spec_round_trips():
    spec = ReelSpec.model_validate(FULL)
    assert json.loads(dump_spec(spec)) == FULL


@pytest.mark.parametrize("change", [
    {"surprise": 1},
    {"look": "not-a-look"},
    {"platform": "myspace"},
    {"fps": 25},
    {"version": 2},
    {"title": ""},
    {"clips": [{"file": "a.mp4", "start": 2.0, "end": 2.0}]},
    {"clips": [{"file": "a.mp4", "end": 2.0, "transition": "spin"}]},
    {"clips": [{"file": "a.mp4", "end": 2.0, "speed": 5}]},
    {"texts": [{"text": "x", "size": 300}]},
    {"texts": [{"text": "x", "color": "red"}]},
    {"texts": [{"text": "x", "entrance": "explode"}]},
    {"post": {"hashtags": ["two words"]}},
])
def test_bad_specs_are_rejected(change):
    with pytest.raises(ValidationError):
        ReelSpec.model_validate({**FULL, **change})


def test_hashtags_are_normalised():
    spec = ReelSpec.model_validate({**FULL, "post": {"hashtags": ["morning", " #x ", ""]}})
    assert spec.post.hashtags == ["#morning", "#x"]


def test_caption_text():
    spec = ReelSpec.model_validate(FULL)
    assert caption_text(spec) == "My routine\n\n#morning #routine"
    assert caption_text(skeleton("a")) == ""


def test_skeleton_is_valid_and_empty():
    s = skeleton("morning-routine", "youtube")
    assert (s.title, s.platform, s.clips) == ("Morning routine", "youtube", [])


def test_new_reel_refuses_to_overwrite(studio):
    path = new_reel(studio, "demo")
    assert path == studio / "reels/demo/spec.json"
    assert load_spec(path).title == "Demo"
    with pytest.raises(FileExistsError):
        new_reel(studio, "demo")
    new_reel(studio, "demo", "tiktok", force=True)
    assert load_spec(path).platform == "tiktok"
    assert len(revisions(path.parent)) == 1  # the replaced spec was kept


def test_save_keeps_one_revision_per_save(studio):
    folder = studio / "reels/demo"
    folder.mkdir(parents=True)
    first = ReelSpec.model_validate(FULL)
    save_spec(folder, first)
    assert revisions(folder) == []
    save_spec(folder, first.model_copy(update={"title": "Second"}))
    save_spec(folder, first.model_copy(update={"title": "Third"}))
    revs = revisions(folder)
    assert [load_spec(r).title for r in revs] == ["Morning routine", "Second"]
    assert load_spec(folder / "spec.json").title == "Third"


def test_save_refuses_an_invalid_spec_and_keeps_the_file(studio):
    folder = studio / "reels/demo"
    folder.mkdir(parents=True)
    save_spec(folder, ReelSpec.model_validate(FULL))
    before = (folder / "spec.json").read_text()
    with pytest.raises(ValidationError):
        save_spec(folder, ReelSpec.model_validate(FULL).model_copy(update={"fps": 25}))
    assert (folder / "spec.json").read_text() == before


def test_slugs_lists_only_reels_with_a_spec(studio):
    new_reel(studio, "b-reel")
    new_reel(studio, "a-reel")
    (studio / "reels/no-spec").mkdir()
    (studio / "reels/Bad Name").mkdir()
    assert workspace.slugs(studio) == ["a-reel", "b-reel"]
