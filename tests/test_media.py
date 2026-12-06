import pytest

from reelcut.media import MediaError, clip_from_file, probe


def test_probe_video_photo_and_audio(media):
    v = probe(media["landscape"])
    assert (v.width, v.height, v.has_audio, v.still) == (1280, 720, True, False)
    assert v.duration == pytest.approx(4.0, abs=0.1)
    assert probe(media["silent"]).has_audio is False
    p = probe(media["photo"])
    assert p.still and (p.width, p.height) == (1200, 1600)
    s = probe(media["song"])
    assert s.has_audio and not s.has_video


def test_clip_from_file(media):
    c = clip_from_file(media["landscape"])
    assert c.out == pytest.approx(c.source_duration) and c.audio
    photo = clip_from_file(media["photo"])
    assert photo.still and not photo.audio and photo.out == 2.5 and photo.source_duration == 30.0


def test_missing_file(tmp_path):
    with pytest.raises(MediaError):
        probe(str(tmp_path / "nope.mp4"))


def test_rotated_phone_video_reports_its_upright_size(media):
    r = probe(media["rotated"])
    assert abs(r.rotation) == 90 and (r.width, r.height) == (720, 1280)
    assert probe(media["landscape"]).rotation == 0
    c = clip_from_file(media["rotated"])
    assert (c.width, c.height) == (720, 1280)
