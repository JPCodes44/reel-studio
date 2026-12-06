"""Where things sit in time. A port of Project::clipStarts/overlap/locate."""

from __future__ import annotations

from . import constants as C
from .model import Clip, Project


def overlap(clips: list[Clip], index: int) -> float:
    """Seconds clip `index` and the next one share during its transition."""
    if index < 0 or index + 1 >= len(clips):
        return 0.0
    a = clips[index]
    if not a.transition or a.transition not in C.TRANSITIONS:
        return 0.0
    limit = min(a.duration, clips[index + 1].duration) / 2.0
    return max(0.0, min(a.transition_seconds, limit))


def clip_starts(clips: list[Clip]) -> list[float]:
    """Each clip's start on the timeline, then the end of the last one."""
    starts: list[float] = []
    start = 0.0
    for i, clip in enumerate(clips):
        starts.append(start)
        start += clip.duration - overlap(clips, i)
    starts.append(start)
    return starts


def duration(project: Project) -> float:
    return clip_starts(project.clips)[-1]


def locate(clips: list[Clip], t: float) -> tuple[int, float] | None:
    """The clip showing at timeline time t and the source time in it.

    During a transition the outgoing clip owns the time. The last clip owns the
    very end, so the playhead can rest there.
    """
    starts = clip_starts(clips)
    for i, clip in enumerate(clips):
        if t < starts[i] + clip.duration or i == len(clips) - 1:
            local = min(max(t - starts[i], 0.0), clip.duration)
            return i, clip.in_ + local * clip.speed
    return None


def overlay_end(clip: Clip) -> float:
    return clip.place.start + clip.duration
