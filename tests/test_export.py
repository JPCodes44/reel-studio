import io
import subprocess

import pytest
from PIL import Image

from reelcut.core import constants as C
from reelcut.core import timeline
from reelcut.core.model import Clip, Effect, Placement, Project, Text, Track, Word
from reelcut.export import ExportError, export, export_photos, render_frame
from reelcut.media import clip_from_file, probe


def base_project(media, **clip_kw) -> Project:
    p = Project()
    a = clip_from_file(media["landscape"])
    a.out = 2.0
    for k, v in clip_kw.items():
        setattr(a, k, v)
    b = clip_from_file(media["portrait"])
    b.out = 2.0
    p.clips.extend([a, b])
    return p


def loudness(path) -> float:
    out = subprocess.run(["ffmpeg", "-hide_banner", "-nostats", "-i", path, "-af", "ebur128", "-f", "null", "-"],
                         capture_output=True, text=True).stderr
    summary = out[out.rindex("Summary:"):]
    return float(summary.split("I:")[1].split("LUFS")[0])


def check_output(path, expected, fps=30):
    info = probe(path)
    assert (info.width, info.height, info.video_codec, info.audio_codec) == (1080, 1920, "h264", "aac")
    assert (info.sample_rate, info.channels) == (48000, 2)
    assert info.duration == pytest.approx(expected, abs=0.15)


@pytest.mark.slow
def test_full_export(media, tmp_path):
    p = base_project(media)
    p.music.path = media["song"]
    p.captions.words = [Word("hello", 0.2, 0.6), Word("world", 0.6, 1.2)]
    p.texts.append(Text(text="Hook!", start=0.0, end=1.5))
    p.texts.append(Text(text="Bend", style="fisheye", start=1.0, end=3.0))
    p.look.filter = "punch"
    p.look.exposure = 0.2
    p.effects.append(Effect("vignette", start=0.5, end=1.5))
    seen = []
    result = export(p, tmp_path / "out.mp4", progress=seen.append)
    check_output(result.output, timeline.duration(p))
    assert loudness(result.output) == pytest.approx(-14.0, abs=1.5)
    assert seen and seen[-1] > 0.9
    assert result.warnings == []


@pytest.mark.slow
@pytest.mark.parametrize("transition", sorted(C.TRANSITIONS))
def test_each_transition(media, tmp_path, transition):
    p = base_project(media, transition=transition)
    result = export(p, tmp_path / "t.mp4")
    check_output(result.output, 3.5)


@pytest.mark.slow
@pytest.mark.parametrize("kind", sorted(C.EFFECTS))
def test_each_effect(media, tmp_path, kind):
    p = base_project(media)
    p.effects.append(Effect(kind, start=0.5, end=2.5))
    check_output(export(p, tmp_path / "e.mp4").output, 4.0)


@pytest.mark.slow
@pytest.mark.parametrize("body", sorted(C.BODY_EFFECTS))
def test_body_effect_with_a_mask(media, tmp_path, body):
    p = base_project(media, body=body)
    result = export(p, tmp_path / "b.mp4", masks={p.clips[0].id: media["mask"]})
    check_output(result.output, 4.0)
    assert result.warnings == []


@pytest.mark.slow
def test_body_effect_without_a_mask_warns_and_renders(media, tmp_path):
    p = base_project(media, body="color-pop")
    result = export(p, tmp_path / "b.mp4")
    assert len(result.warnings) == 1 and "mask" in result.warnings[0]


@pytest.mark.slow
def test_overlay_photo_and_60fps(media, tmp_path):
    p = base_project(media)
    p.fps = 60
    overlay = Track(kind="overlay")
    photo = clip_from_file(media["photo"])
    photo.place = Placement(start=0.5, scale=0.4, x=0.7, y=0.3)
    overlay.items.append(photo)
    p.tracks.append(overlay)
    result = export(p, tmp_path / "o.mp4")
    check_output(result.output, 4.0, fps=60)


@pytest.mark.slow
def test_encoder_fallback(media, tmp_path):
    result = export(base_project(media), tmp_path / "f.mp4", encoders=("no_such_encoder", "libx264"))
    assert result.encoder == "libx264"


@pytest.mark.slow
def test_frame_and_photos(media, tmp_path):
    p = base_project(media)
    png = render_frame(p, 1.0, width=540)
    assert Image.open(io.BytesIO(png)).size == (540, 960)
    files = export_photos(p, tmp_path / "set")
    assert [f.rsplit("/", 1)[1] for f in files] == ["01.jpg", "02.jpg"]
    assert Image.open(files[0]).size == (1080, 1920)


def test_missing_media_is_named(tmp_path):
    p = Project()
    p.clips.append(Clip(str(tmp_path / "gone.mp4"), out=1.0))
    with pytest.raises(ExportError, match="gone.mp4"):
        export(p, tmp_path / "x.mp4")


def test_empty_project(tmp_path):
    with pytest.raises(ExportError, match="no clips"):
        export(Project(), tmp_path / "x.mp4")
