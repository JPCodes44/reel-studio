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
