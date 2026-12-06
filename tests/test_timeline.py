from reelcut.core import timeline
from reelcut.core.model import Clip, Project


def clips_with(transition=None, seconds=0.5):
    a = Clip("/a.mp4", out=2.0, source_duration=10.0, transition=transition, transition_seconds=seconds)
    b = Clip("/b.mp4", out=2.0, source_duration=10.0)
    return [a, b]


def test_cut_has_no_overlap():
    clips = clips_with()
    assert timeline.overlap(clips, 0) == 0.0
    assert timeline.clip_starts(clips) == [0.0, 2.0, 4.0]


def test_transition_overlaps_and_is_capped_at_half_the_shorter_clip():
    clips = clips_with("dissolve", 0.5)
    assert timeline.overlap(clips, 0) == 0.5
    assert timeline.clip_starts(clips) == [0.0, 1.5, 3.5]
    clips = clips_with("dissolve", 2.0)
    assert timeline.overlap(clips, 0) == 1.0


def test_last_clip_transition_is_ignored():
    clips = clips_with()
    clips[1].transition = "dissolve"
    assert timeline.overlap(clips, 1) == 0.0


def test_duration_and_locate_with_speed():
    p = Project()
    p.clips.append(Clip("/a.mp4", in_=1.0, out=5.0, speed=2.0, source_duration=10.0))
    p.clips.append(Clip("/b.mp4", out=3.0, source_duration=10.0))
    assert timeline.duration(p) == 5.0
    assert timeline.locate(p.clips, 1.0) == (0, 3.0)
    assert timeline.locate(p.clips, 2.5) == (1, 0.5)
    assert timeline.locate(p.clips, 99.0) == (1, 3.0)
    assert timeline.locate([], 1.0) is None
