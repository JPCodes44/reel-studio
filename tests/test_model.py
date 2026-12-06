import pytest

from reelcut.core.model import (
    Clip, Effect, Placement, Project, Text, Track, ValidationError, Word, from_dict, parse_color, to_dict,
)


def make_project() -> Project:
    p = Project()
    p.clips.append(Clip("/media/a.mp4", in_=0.0, out=3.0, source_duration=10.0, width=1920, height=1080))
    p.texts.append(Text(text="Hello", start=0.5, end=2.0))
    p.effects.append(Effect("shake", start=1.0, end=2.0))
    p.captions.words = [Word("hi", 0.1, 0.4), Word("there", 0.4, 0.9)]
    return p


def test_default_project_with_content_validates():
    make_project().validate()


def test_round_trip_is_lossless():
    p = make_project()
    data = to_dict(p)
    assert data["tracks"][0]["items"][0]["in"] == 0.0
    assert "in_" not in data["tracks"][0]["items"][0]
    again = from_dict(Project, data)
    assert to_dict(again) == data


def test_out_of_range_is_rejected_with_its_path():
    p = make_project()
    p.clips[0].speed = 5.0
    with pytest.raises(ValidationError) as err:
        p.validate()
    assert err.value.path == "tracks[0].items[0].speed"


def test_unknown_field_is_rejected():
    data = to_dict(make_project())
    data["texts"][0]["colour"] = "#fff"
    with pytest.raises(ValidationError) as err:
        from_dict(Project, data)
    assert err.value.path.endswith("texts[0].colour")


def test_wrong_type_is_rejected():
    data = to_dict(make_project())
    data["fps"] = "thirty"
    with pytest.raises(ValidationError):
        from_dict(Project, data)


def test_overlay_clips_need_placement_and_no_overlap():
    p = make_project()
    track = Track(kind="overlay")
    track.items.append(Clip("/media/b.mp4", out=2.0, source_duration=5.0, place=Placement(start=0.0)))
    track.items.append(Clip("/media/b.mp4", out=2.0, source_duration=5.0, place=Placement(start=1.0)))
    p.tracks.append(track)
    with pytest.raises(ValidationError, match="overlap"):
        p.validate()
    track.items[1].place.start = 2.0
    p.validate()
    track.items[1].place = None
    with pytest.raises(ValidationError, match="placement"):
        p.validate()


def test_duplicate_ids_are_rejected():
    p = make_project()
    p.texts.append(Text(text="Again", id=p.texts[0].id))
    with pytest.raises(ValidationError, match="used twice"):
        p.validate()


def test_photo_rules():
    p = Project()
    p.clips.append(Clip("/media/p.png", out=2.5, still=True, audio=False, source_duration=30.0))
    p.validate()
    p.clips[0].audio = True
    with pytest.raises(ValidationError, match="sound"):
        p.validate()


def test_text_defaults_follow_the_style():
    plain = Text(text="x")
    fish = Text(text="x", style="fisheye")
    assert plain.font_of() == "Noto Sans" and plain.bold_of() is True
    assert fish.font_of() == "Liberation Serif" and fish.bold_of() is False
    assert plain.color_of("fill") == (255, 255, 255, 255)
    assert fish.color_of("fill") == (255, 238, 0, 255)
    assert fish.color_of("shadow") == (0, 0, 0, 0x8C)
    assert plain.outline_width_of() == 8 and fish.outline_width_of() == 0


def test_bad_color_is_rejected():
    p = make_project()
    p.texts[0].fill = "yellow"
    with pytest.raises(ValidationError, match="#RRGGBB"):
        p.validate()


def test_parse_color():
    assert parse_color("#102030") == (16, 32, 48, 255)
    assert parse_color("#10203040") == (16, 32, 48, 64)


def test_clip_duration_uses_speed():
    assert Clip("/a.mp4", in_=1.0, out=5.0, speed=2.0).duration == 2.0
