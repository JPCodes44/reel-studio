import pytest

from reelcut.core.edits import (
    Batch, EditError, History, Insert, Move, Remove, SetProps, command_from_dict,
)
from reelcut.core.model import Clip, Project, Text, ValidationError, to_dict


def project() -> Project:
    p = Project()
    p.clips.append(Clip("/a.mp4", out=2.0, source_duration=5.0, id="clip_a"))
    p.clips.append(Clip("/b.mp4", out=2.0, source_duration=5.0, id="clip_b"))
    p.texts.append(Text(text="Hi", id="txt_1"))
    return p


def roundtrip(cmd):
    p = project()
    before = to_dict(p)
    inverse = cmd.apply(p)
    assert to_dict(p) != before
    inverse.apply(p)
    assert to_dict(p) == before


def test_every_primitive_inverts_exactly():
    roundtrip(SetProps("clip_a", {"speed": 2.0, "in": 0.5}))
    roundtrip(SetProps("look", {"grade": {"contrast": 1.5}}))
    roundtrip(SetProps("project", {"fps": 60}))
    roundtrip(Insert("texts", 0, {"text": "New", "id": "txt_new"}))
    roundtrip(Remove("clip_a"))


def test_move_within_main_track():
    p = project()
    cmd = Move("clip_b", f"track:{p.tracks[0].id}", 0)
    inverse = cmd.apply(p)
    assert [c.id for c in p.clips] == ["clip_b", "clip_a"]
    inverse.apply(p)
    assert [c.id for c in p.clips] == ["clip_a", "clip_b"]


def test_batch_rolls_back_when_a_step_fails():
    p = project()
    before = to_dict(p)
    with pytest.raises(EditError):
        Batch([SetProps("clip_a", {"speed": 2.0}), Remove("nope")]).apply(p)
    assert to_dict(p) == before


def test_unknown_or_readonly_fields_are_refused():
    p = project()
    with pytest.raises(EditError):
        SetProps("clip_a", {"colour": 1}).apply(p)
    with pytest.raises(EditError):
        SetProps("clip_a", {"id": "x"}).apply(p)
    with pytest.raises(EditError):
        SetProps("project", {"schema": 2}).apply(p)
    with pytest.raises(EditError):
        SetProps("clip_a", {"in_": 0.5}).apply(p)


def test_main_track_cannot_be_removed():
    p = project()
    with pytest.raises(EditError):
        Remove(p.tracks[0].id).apply(p)


def test_history_undo_redo_and_validation_rollback():
    h = History(project())
    start = to_dict(h.project)
    h.apply(SetProps("clip_a", {"speed": 2.0}))
    h.apply(Insert("texts", 1, {"text": "Two"}))
    after = to_dict(h.project)
    assert h.undo() and h.undo()
    assert to_dict(h.project) == start
    assert not h.undo()
    assert h.redo() and h.redo()
    assert to_dict(h.project) == after
    with pytest.raises(ValidationError):
        h.apply(SetProps("clip_a", {"speed": 9.0}))
    assert to_dict(h.project) == after
    assert h.can_undo and not h.can_redo


def test_redo_of_insert_keeps_the_same_id():
    h = History(project())
    h.apply(Insert("texts", 1, {"text": "Two"}))
    new_id = h.project.texts[1].id
    h.undo()
    h.redo()
    assert h.project.texts[1].id == new_id


def test_commands_round_trip_through_dicts():
    cmd = Batch([SetProps("clip_a", {"speed": 2.0}), Insert("texts", 0, {"text": "x"}),
                 Remove("txt_1"), Move("clip_b", "track:t", 0)])
    assert command_from_dict(cmd.to_dict()).to_dict() == cmd.to_dict()
    with pytest.raises(EditError):
        command_from_dict({"op": "explode"})


def test_insert_main_track_position_is_refused_and_project_unchanged():
    h = History(project())
    before = to_dict(h.project)
    with pytest.raises(EditError):
        h.apply(Insert("tracks", 0, {"kind": "overlay"}))
    assert to_dict(h.project) == before
    assert not h.can_undo


def test_insert_with_a_used_id_is_refused_and_original_survives():
    h = History(project())
    before = to_dict(h.project)
    with pytest.raises(EditError):
        h.apply(Insert("texts", 1, {"text": "Two", "id": "txt_1"}))
    assert to_dict(h.project) == before
    assert h.project.texts[0].text == "Hi"
    assert not h.can_undo


def test_overlay_track_with_a_bad_kind_is_refused_and_project_unchanged():
    h = History(project())
    before = to_dict(h.project)
    with pytest.raises(ValidationError):
        h.apply(Insert("tracks", 1, {"kind": "main"}))
    assert to_dict(h.project) == before


def test_batch_valid_per_step_but_invalid_as_a_whole_is_rolled_back():
    h = History(project())
    before = to_dict(h.project)
    overlay = {
        "kind": "overlay",
        "items": [
            {"path": "/c.mp4", "out": 2.0, "source_duration": 5.0, "place": {"start": 0.0}},
            {"path": "/d.mp4", "out": 2.0, "source_duration": 5.0, "place": {"start": 1.0}},
        ],
    }
    batch = Batch([SetProps("clip_a", {"speed": 2.0}), Insert("tracks", 1, overlay)])
    with pytest.raises(ValidationError, match="overlap"):
        h.apply(batch)
    assert to_dict(h.project) == before
    assert not h.can_undo


def test_undo_stack_is_capped_at_the_limit():
    h = History(project(), limit=3)
    for speed in (1.5, 1.6, 1.7, 1.8, 1.9):
        h.apply(SetProps("clip_a", {"speed": speed}))
    undone = 0
    while h.undo():
        undone += 1
    assert undone == 3
    assert h.project.clips[0].speed == 1.6


def test_history_limit_must_be_positive():
    with pytest.raises(ValueError):
        History(project(), limit=0)


@pytest.mark.parametrize("target,props", [
    ("clip_a", {"path": "rel.mp4"}),
    ("music", {"path": "song.m4a"}),
    ("look", {"lut": "looks/warm.cube"}),
])
def test_relative_media_paths_are_rejected_and_rolled_back(target, props):
    h = History(project())
    before = to_dict(h.project)
    with pytest.raises(ValidationError, match="absolute"):
        h.apply(SetProps(target, props))
    assert to_dict(h.project) == before and not h.can_undo
    h.apply(SetProps("music", {"path": "/media/song.m4a"}))  # absolute is fine


@pytest.mark.parametrize("bad", ["music", "project", "texts", "track:x", "a b", "clip/1"])
def test_reserved_or_odd_ids_are_rejected(bad):
    h = History(project())
    before = to_dict(h.project)
    with pytest.raises(ValidationError, match="reserved|may only hold"):
        h.apply(Insert("texts", 0, {"text": "New", "id": bad}))
    assert to_dict(h.project) == before


def test_generated_ids_fit_the_id_rules():
    from reelcut.core.ids import new_id
    from reelcut.core.model import ID_PATTERN
    assert all(ID_PATTERN.fullmatch(new_id(prefix)) for prefix in ("clip", "trk", "txt", "fx"))
