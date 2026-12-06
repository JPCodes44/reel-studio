import pytest

from reelcut.core import ops, timeline
from reelcut.core.edits import EditError, History
from reelcut.core.model import Clip, Project


def history() -> History:
    p = Project()
    p.clips.append(Clip("/a.mp4", out=4.0, source_duration=10.0, transition="dissolve", id="clip_a"))
    p.clips.append(Clip("/b.mp4", out=4.0, source_duration=10.0, id="clip_b"))
    return History(p)


def test_split_moves_the_transition_to_the_second_piece():
    h = history()
    h.apply(ops.split(h.project, 1.0))
    a1, a2, b = h.project.clips
    assert (a1.in_, a1.out, a1.transition) == (0.0, 1.0, None)
    assert (a2.in_, a2.out, a2.transition) == (1.0, 4.0, "dissolve")
    assert a2.id != a1.id
    h.undo()
    assert [c.id for c in h.project.clips] == ["clip_a", "clip_b"]


def test_split_refuses_the_edge():
    h = history()
    with pytest.raises(EditError):
        ops.split(h.project, 0.001)


def test_trim_and_validation():
    h = history()
    h.apply(ops.trim(h.project, "clip_b", in_=1.0, out=3.0))
    assert h.project.clips[1].duration == 2.0


def test_cut_ranges_keeps_pieces_in_order():
    h = history()
    h.apply(ops.cut_ranges(h.project, "clip_a", [(0.0, 1.0), (2.0, 3.5)]))
    pieces = h.project.clips[:2]
    assert [(c.in_, c.out) for c in pieces] == [(0.0, 1.0), (2.0, 3.5)]
    assert pieces[0].transition is None and pieces[1].transition == "dissolve"
    assert h.project.clips[2].id == "clip_b"


def test_add_text_default_end_and_add_effect():
    h = history()
    h.apply(ops.add_text(h.project, "Hook", 0.5))
    assert h.project.texts[0].end == pytest.approx(3.5)
    h.apply(ops.add_effect(h.project, "shake", 1.0, intensity=0.9))
    assert h.project.effects[0].end == pytest.approx(2.5)
    assert h.project.effects[0].intensity == 0.9


def test_add_overlay_reuses_a_free_track_or_makes_one():
    h = history()
    h.apply(ops.add_overlay(h.project, Clip("/c.mp4", out=2.0, source_duration=5.0), start=0.0, scale=0.5))
    h.apply(ops.add_overlay(h.project, Clip("/c.mp4", out=2.0, source_duration=5.0), start=3.0))
    assert len(h.project.tracks) == 2 and len(h.project.tracks[1].items) == 2
    h.apply(ops.add_overlay(h.project, Clip("/c.mp4", out=2.0, source_duration=5.0), start=1.0))
    assert len(h.project.tracks) == 3
    assert timeline.overlay_end(h.project.tracks[2].items[0]) == 3.0


def test_add_overlay_drops_main_track_only_settings_including_the_grade():
    from reelcut.core.model import Grade
    h = history()
    clip = Clip("/c.mp4", out=2.0, source_duration=5.0, transition="dissolve", body="backdrop", motion="zoom-in",
                grade=Grade(contrast=1.5))
    h.apply(ops.add_overlay(h.project, clip, start=0.0))
    added = h.project.tracks[1].items[0]
    assert added.grade == Grade() and added.transition is None and added.body is None and added.motion == "none"


def test_move_and_remove():
    h = history()
    h.apply(ops.move_clip(h.project, "clip_b", 0))
    assert h.project.clips[0].id == "clip_b"
    h.apply(ops.remove("clip_b"))
    assert [c.id for c in h.project.clips] == ["clip_a"]
