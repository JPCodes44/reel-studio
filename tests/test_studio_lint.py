import json
import os

import pytest

from reelcut.media import MediaInfo
from reelcut.studio.lint import Issue, has_errors, lint, safe_zone
from reelcut.studio.spec import ReelSpec

INFOS = {
    "a.mp4": dict(duration=10.0, width=1920, height=1080, has_video=True, has_audio=True, still=False),
    "b.mp4": dict(duration=4.0, width=1080, height=1920, has_video=True, has_audio=False, still=False),
    "long.mp4": dict(duration=200.0, width=1080, height=1920, has_video=True, has_audio=True, still=False),
    "photo.png": dict(duration=0.04, width=1200, height=1600, has_video=True, has_audio=False, still=True),
    "song.m4a": dict(duration=30.0, width=0, height=0, has_video=False, has_audio=True, still=False),
}


def probe(path):
    return MediaInfo(path=path, video_codec="h264", audio_codec="aac", sample_rate=48000, channels=2,
                     **INFOS[os.path.basename(path)])


@pytest.fixture
def ws(studio):
    for name in INFOS:
        (studio / "media" / name).write_bytes(b"x")
    (studio / "reels/demo").mkdir(parents=True)
    return studio


CLEAN = {
    "title": "Demo", "platform": "instagram",
    "clips": [{"file": "a.mp4", "end": 3.0}, {"file": "b.mp4", "end": 3.0}],
    "texts": [{"text": "Hook", "at": 0.0, "duration": 2.0, "y": 0.2, "size": 80}],
    "post": {"caption": "hi", "hashtags": ["#a"]},
}


def run(ws, **change):
    return lint(ReelSpec.model_validate({**CLEAN, **change}), ws, "demo", probe=probe)


def wheres(issues, level):
    return [i.where for i in issues if i.level == level]


def test_clean_spec_has_no_issues(ws):
    assert run(ws) == []


def test_empty_reel(ws):
    issues = run(ws, clips=[], texts=[])
    assert "clips" in wheres(issues, "error") and has_errors(issues)


def test_missing_file(ws):
    issues = run(ws, clips=[{"file": "nope.mp4", "end": 1.0}])
    assert wheres(issues, "error")[0] == "clips[0].file"


def test_file_outside_media(ws):
    issues = run(ws, clips=[{"file": "../settings.json", "end": 1.0}])
    assert "not inside media" in str(issues[0])


def test_end_past_the_source(ws):
    assert "clips[0].end" in wheres(run(ws, clips=[{"file": "b.mp4", "end": 5.0}]), "error")


def test_too_long_for_the_platform(ws):
    issues = run(ws, platform="facebook", clips=[{"file": "long.mp4", "end": 100.0}])
    assert any("facebook allows 90" in i.message for i in issues if i.level == "error")


def test_very_short_reel_warns(ws):
    issues = run(ws, clips=[{"file": "a.mp4", "end": 1.0}], texts=[])
    assert wheres(issues, "warning") == ["clips"]


def test_text_outside_the_safe_zone_is_an_error(ws):
    issues = run(ws, texts=[{"text": "Low", "y": 0.95}])
    assert "texts[0].y" in wheres(issues, "error")


def test_text_that_may_spill_is_a_warning(ws):
    issues = run(ws, texts=[{"text": "x" * 40, "size": 120}])
    assert wheres(issues, "warning") == ["texts[0]"]


def test_text_after_the_end(ws):
    issues = run(ws, texts=[{"text": "Late", "at": 9.0}])
    assert "texts[0].at" in wheres(issues, "error")


def test_caption_too_long(ws):
    issues = run(ws, platform="tiktok", post={"caption": "x" * 2300})
    assert "post.caption" in wheres(issues, "error")


def test_too_many_instagram_hashtags(ws):
    issues = run(ws, post={"caption": "hi", "hashtags": [f"t{i}" for i in range(31)]})
    assert "post.hashtags" in wheres(issues, "error")


def test_too_many_youtube_hashtags_warns(ws):
    issues = run(ws, platform="youtube", post={"caption": "hi", "hashtags": [f"t{i}" for i in range(16)]})
    assert "post.hashtags" in wheres(issues, "warning")


def test_partial_volume_warns(ws):
    issues = run(ws, clips=[{"file": "a.mp4", "end": 3.0, "volume": 0.5}])
    assert wheres(issues, "warning") == ["clips[0].volume"]


def test_missing_words_json(ws):
    issues = run(ws, captions={"source": "words.json"})
    assert any("reelcut transcribe demo" in i.message for i in issues if i.level == "error")
    (ws / "reels/demo/words.json").write_text(json.dumps({"version": 1, "words": []}))
    assert run(ws, captions={"source": "words.json"}) == []


def test_captions_outside_the_safe_zone(ws):
    (ws / "reels/demo/words.json").write_text(json.dumps({"version": 1, "words": []}))
    assert "captions.y" in wheres(run(ws, captions={"source": "words.json", "y": 0.95}), "error")


def test_music_checks(ws):
    assert "music.file" in wheres(run(ws, music={"file": "b.mp4"}), "error")  # no sound in it
    assert "music.start" in wheres(run(ws, music={"file": "song.m4a", "start": 40}), "error")
    assert run(ws, music={"file": "song.m4a"}) == []


def test_engine_rules_surface(ws):
    issues = run(ws, clips=[{"file": "photo.png", "end": 2.0, "speed": 2.0}])
    assert any("speed" in str(i) for i in issues if i.level == "error")


def test_last_transition_warns(ws):
    issues = run(ws, clips=[{"file": "a.mp4", "end": 3.0, "transition": "flash"}])
    assert wheres(issues, "warning") == ["clips[0].transition"]


def test_motion_on_video_warns(ws):
    issues = run(ws, clips=[{"file": "a.mp4", "end": 3.0, "motion": "zoom-in"}])
    assert wheres(issues, "warning") == ["clips[0].motion"]


def test_no_caption_warns(ws):
    assert wheres(run(ws, post={"caption": ""}), "warning") == ["post.caption"]


def test_issue_text_and_dict():
    i = Issue("error", "clips[0].end", "too late")
    assert str(i) == "clips[0].end: too late"
    assert i.as_dict() == {"level": "error", "where": "clips[0].end", "message": "too late"}


def test_safe_zone():
    assert safe_zone("instagram") == (40, 220, 950, 1500)
