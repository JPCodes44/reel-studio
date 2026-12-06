import json
import os

import pytest

from reelcut.core import projectfile
from reelcut.core.importer import _caption_home
from reelcut.core.model import ValidationError, to_dict
from reelcut.media import MediaInfo
from reelcut.studio.convert import ConvertError, load_words, to_project
from reelcut.studio.spec import ReelSpec

INFOS = {
    "a.mp4": dict(duration=10.0, width=1920, height=1080, has_video=True, has_audio=True, still=False),
    "b.mp4": dict(duration=4.0, width=1080, height=1920, has_video=True, has_audio=False, still=False),
    "photo.png": dict(duration=0.04, width=1200, height=1600, has_video=True, has_audio=False, still=True),
    "song.m4a": dict(duration=30.0, width=0, height=0, has_video=False, has_audio=True, still=False),
}


def probe(path):
    return MediaInfo(path=path, video_codec="h264", audio_codec="aac", sample_rate=48000, channels=2,
                     **INFOS[os.path.basename(path)])


SPEC = {
    "title": "Demo", "platform": "tiktok",
    "clips": [
        {"file": "clips/a.mp4", "start": 0.5, "end": 3.0, "zoom": 1.2, "pan_y": -0.2, "transition": "dissolve"},
        {"file": "photo.png", "end": 2.0, "motion": "zoom-in"},
    ],
    "overlays": [{"file": "clips/b.mp4", "at": 1.0, "duration": 1.5, "x": 0.7, "y": 0.3, "scale": 0.4}],
    "texts": [{"text": "Wait for it", "at": 0.0, "duration": 2.0, "color": "#ffee00"}],
    "captions": {"source": "words.json"},
    "music": {"file": "song.m4a", "start": 2.0, "volume": 0.5},
    "look": "punch",
    "post": {"caption": "My routine", "hashtags": ["morning", "routine"]},
}


def words_file(studio, words=None):
    folder = studio / "reels/demo"
    folder.mkdir(parents=True, exist_ok=True)
    words = words if words is not None else [{"text": "hello", "start": 0.2, "end": 0.6}]
    (folder / "words.json").write_text(json.dumps({"version": 1, "words": words}))


def convert(studio, **change):
    return to_project(ReelSpec.model_validate({**SPEC, **change}), studio, "demo", probe=probe)


def test_main_clips(studio):
    words_file(studio)
    p = convert(studio)
    a, photo = p.clips
    assert a.path == str((studio / "media/clips/a.mp4").resolve())
    assert (a.in_, a.out, a.zoom, a.pan_y, a.transition, a.audio) == (0.5, 3.0, 1.2, -0.2, "dissolve", True)
    assert (a.width, a.height, a.source_duration, a.still) == (1920, 1080, 10.0, False)
    assert (photo.still, photo.audio, photo.source_duration, photo.motion) == (True, False, 30.0, "zoom-in")
    assert [c.id for c in p.clips] == ["clip_0", "clip_1"]
    assert p.tracks[0].id == "trk_main"


def test_overlay_goes_on_an_overlay_track(studio):
    words_file(studio)
    p = convert(studio)
    (ovl,) = p.overlay_clips()
    assert (ovl.id, p.tracks[1].id, ovl.audio) == ("ovl_0", "trk_ov0", False)
    assert (ovl.in_, ovl.out) == (0.0, 1.5)
    assert (ovl.place.start, ovl.place.x, ovl.place.y, ovl.place.scale) == (1.0, 0.7, 0.3, 0.4)


def test_overlapping_overlays_get_their_own_tracks(studio):
    words_file(studio)
    overlays = [{"file": "clips/b.mp4", "at": 0.0, "duration": 1.0},
                {"file": "clips/b.mp4", "at": 0.5, "duration": 1.0},
                {"file": "photo.png", "at": 1.0, "duration": 1.0}]
    p = convert(studio, overlays=overlays)
    assert [[c.id for c in t.items] for t in p.tracks[1:]] == [["ovl_0", "ovl_2"], ["ovl_1"]]


def test_texts(studio):
    words_file(studio)
    (t,) = convert(studio).texts
    assert (t.text, t.start, t.end, t.fill, t.animation, t.style, t.id) == (
        "Wait for it", 0.0, 2.0, "#FFEE00", "pop", "plain", "txt_0")


def test_captions_come_from_words_json_at_the_platform_home(studio):
    words_file(studio)
    c = convert(studio).captions
    assert [(w.text, w.start, w.end) for w in c.words] == [("hello", 0.2, 0.6)]
    assert (c.x, c.y) == _caption_home("tiktok")
    assert c.auto is True
    moved = convert(studio, captions={"source": "words.json", "y": 0.6, "style": "box"}).captions
    assert (moved.y, moved.auto, moved.style) == (0.6, False, "box")


def test_no_captions(studio):
    assert convert(studio, captions={"source": "none"}).captions.words == []


def test_music_look_post(studio):
    words_file(studio)
    p = convert(studio)
    assert p.music.path == str((studio / "media/song.m4a").resolve())
    assert (p.music.offset, p.music.volume, p.music.duck) == (2.0, 0.5, True)
    assert p.look.filter == "punch"
    assert (p.post.caption, p.post.hashtags, p.post.platform) == ("My routine", "#morning #routine", "tiktok")
    assert convert(studio, music=None, look=None).music.path is None


def test_volume_zero_mutes(studio):
    words_file(studio)
    p = convert(studio, clips=[{"file": "clips/a.mp4", "end": 2.0, "volume": 0}])
    assert p.clips[0].audio is False


def test_converting_twice_is_identical(studio):
    words_file(studio)
    assert to_dict(convert(studio)) == to_dict(convert(studio))


def test_result_is_a_valid_engine_project(studio, tmp_path):
    words_file(studio)
    projectfile.save(convert(studio), tmp_path / "p.reel")  # save() validates
    assert len(projectfile.load(tmp_path / "p.reel").clips) == 2


def test_engine_rules_surface_as_validation_errors(studio):
    words_file(studio)
    with pytest.raises(ValidationError, match="speed"):
        convert(studio, clips=[{"file": "photo.png", "end": 2.0, "speed": 2.0}])


def test_audio_only_media_is_not_a_clip(studio):
    with pytest.raises(ConvertError, match="no picture"):
        convert(studio, clips=[{"file": "song.m4a", "end": 2.0}], captions={"source": "none"})


def test_bad_words_json(studio):
    words_file(studio, words=[{"text": "x"}])
    with pytest.raises(ConvertError, match="malformed"):
        convert(studio)
    (studio / "reels/demo/words.json").write_text("not json")
    with pytest.raises(ConvertError, match="readable JSON"):
        load_words(studio / "reels/demo")


def test_missing_words_json_means_no_words(studio):
    assert load_words(studio / "reels/nothing-here") == []
