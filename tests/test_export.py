import io
import os
import subprocess

import numpy as np
import pytest
from PIL import Image

from reelcut.core import constants as C
from reelcut.core import timeline
from reelcut.core.model import Clip, Effect, Placement, Project, Text, Track, Word
from reelcut.export import ExportError, export, export_photos, render_frame
from reelcut.media import clip_from_file, probe



def real_warnings(result):
    """Warnings other than the NVENC fallback, which depends on the machine's GPU driver, not on the code."""
    return [w for w in result.warnings if not w.startswith("h264_nvenc failed")]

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
    assert real_warnings(result) == []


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
    assert real_warnings(result) == []


@pytest.mark.slow
def test_body_effect_without_a_mask_warns_and_renders(media, tmp_path):
    p = base_project(media, body="color-pop")
    result = export(p, tmp_path / "b.mp4")
    assert len(real_warnings(result)) == 1 and "mask" in real_warnings(result)[0]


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


# --- reliability, against a fake ffmpeg (fast) ---

def fake_ffmpeg(monkeypatch, tmp_path, body: str) -> Project:
    script = tmp_path / "fakeffmpeg"
    script.write_text("#!/bin/sh\n" + body)
    script.chmod(0o755)
    monkeypatch.setattr("reelcut.export.FFMPEG", str(script))
    src = tmp_path / "src.mp4"
    src.write_bytes(b"x")
    p = Project()
    p.clips.append(Clip(str(src), out=2.0, source_duration=5.0, width=1080, height=1920))
    return p


def pid_gone(pidfile) -> bool:
    import os
    try:
        os.kill(int(pidfile.read_text()), 0)
    except ProcessLookupError:
        return True
    return False


def test_hanging_ffmpeg_is_killed(monkeypatch, tmp_path):
    import time
    pidfile = tmp_path / "pid"
    p = fake_ffmpeg(monkeypatch, tmp_path, f"echo $$ > {pidfile}\nexec sleep 30\n")
    t0 = time.monotonic()
    with pytest.raises(ExportError, match="too long"):
        export(p, tmp_path / "x.mp4", encoders=("libx264",), timeout=0.5)
    assert time.monotonic() - t0 < 5
    assert pid_gone(pidfile)


def test_raising_callback_leaves_no_process(monkeypatch, tmp_path):
    pidfile = tmp_path / "pid"
    p = fake_ffmpeg(monkeypatch, tmp_path, f"echo $$ > {pidfile}\necho out_time_us=500000\nexec sleep 30\n")

    def boom(_):
        raise KeyError("boom")

    with pytest.raises(KeyError):
        export(p, tmp_path / "x.mp4", progress=boom, timeout=20)
    assert pid_gone(pidfile)
    assert not list(tmp_path.glob("*.part*"))  # pathlib globs match dot files too


def test_failed_export_keeps_existing_output(monkeypatch, tmp_path):
    p = fake_ffmpeg(monkeypatch, tmp_path, "echo nope >&2\nexit 1\n")
    target = tmp_path / "x.mp4"
    target.write_bytes(b"previous good export")
    with pytest.raises(ExportError, match="nvenc.*nope|nope"):
        export(p, target, encoders=("h264_nvenc", "libx264"))
    assert target.read_bytes() == b"previous good export"
    assert not list(tmp_path.glob("*.part*"))


def test_garbage_that_fails_verify_is_not_left_behind(monkeypatch, tmp_path):
    # ffmpeg "succeeds" but writes junk: the last argument is the output file.
    p = fake_ffmpeg(monkeypatch, tmp_path, 'for a; do last="$a"; done\necho junk > "$last"\n')
    with pytest.raises(ExportError, match="libx264"):
        export(p, tmp_path / "x.mp4", encoders=("h264_nvenc", "libx264"))
    assert not (tmp_path / "x.mp4").exists() and not list(tmp_path.glob("*.part*"))


def test_non_utf8_stderr_does_not_hang(monkeypatch, tmp_path):
    p = fake_ffmpeg(monkeypatch, tmp_path,
                    "i=0\nwhile [ $i -lt 3000 ]; do printf '\\377\\376 bad bytes\\n' >&2; i=$((i+1)); done\nexit 1\n")
    with pytest.raises(ExportError, match="bad bytes"):
        export(p, tmp_path / "x.mp4", encoders=("libx264",), timeout=20)


def two_encoders(monkeypatch, tmp_path, pidfile):
    """NVENC hangs silently; libx264 writes the output. _verify is skipped: the fake writes no real video."""
    monkeypatch.setattr("reelcut.export._verify", lambda *args: None)
    return fake_ffmpeg(monkeypatch, tmp_path, f"""case "$*" in *h264_nvenc*) echo $$ > {pidfile}; exec sleep 30;; esac
for a; do last="$a"; done
echo video > "$last"
""")


def test_stalled_first_encoder_is_killed_and_the_fallback_still_runs(monkeypatch, tmp_path):
    import time
    pidfile = tmp_path / "pid"
    p = two_encoders(monkeypatch, tmp_path, pidfile)
    monkeypatch.setattr("reelcut.export.STALL_SECONDS", 0.5)
    t0 = time.monotonic()
    result = export(p, tmp_path / "x.mp4", timeout=20)
    assert time.monotonic() - t0 < 5
    assert result.encoder == "libx264" and result.warnings == ["h264_nvenc failed, used libx264 instead"]
    assert (tmp_path / "x.mp4").read_text() == "video\n"
    assert pid_gone(pidfile)


def test_each_encoder_gets_its_own_budget(monkeypatch, tmp_path):
    # With one shared deadline the hung NVENC used up all the time and libx264 never ran.
    pidfile = tmp_path / "pid"
    p = two_encoders(monkeypatch, tmp_path, pidfile)
    result = export(p, tmp_path / "x.mp4", timeout=1.0)
    assert result.encoder == "libx264"
    assert pid_gone(pidfile)


def test_frozen_out_time_is_killed_as_stalled(monkeypatch, tmp_path):
    import time
    pidfile = tmp_path / "pid"
    p = fake_ffmpeg(monkeypatch, tmp_path, f"""echo $$ > {pidfile}
while true; do echo out_time_us=500000; echo progress=continue; sleep 0.05; done
""")
    monkeypatch.setattr("reelcut.export.STALL_SECONDS", 0.5)
    t0 = time.monotonic()
    with pytest.raises(ExportError, match="no progress"):
        export(p, tmp_path / "x.mp4", encoders=("libx264",), timeout=20)
    assert time.monotonic() - t0 < 5
    assert pid_gone(pidfile)


def test_part_files_are_unique_per_export(tmp_path):
    from reelcut.export import _part_path
    out = str(tmp_path / "x.mp4")
    a, b = _part_path(out), _part_path(out)
    assert a != b and os.path.dirname(a) == str(tmp_path) and a.endswith(".part.mp4")


def test_unrelated_part_named_file_survives_an_export(monkeypatch, tmp_path):
    monkeypatch.setattr("reelcut.export._verify", lambda *args: None)
    p = fake_ffmpeg(monkeypatch, tmp_path, 'for a; do last="$a"; done\necho video > "$last"\n')
    bystander = tmp_path / "x.mp4.part.mp4"
    bystander.write_bytes(b"someone else's file")
    export(p, tmp_path / "x.mp4", encoders=("libx264",))
    assert bystander.read_bytes() == b"someone else's file"
    assert (tmp_path / "x.mp4").read_text() == "video\n"
    assert [f.name for f in tmp_path.glob("*.part.mp4")] == ["x.mp4.part.mp4"]


def test_oversize_fisheye_text_is_an_export_error(monkeypatch, tmp_path):
    p = fake_ffmpeg(monkeypatch, tmp_path, "exit 1\n")
    p.texts.append(Text(text=" ".join(["WORD"] * 16), style="fisheye", size=200, start=0.0, end=1.0))
    with pytest.raises(ExportError, match="too large"):
        export(p, tmp_path / "x.mp4", encoders=("libx264",))
    with pytest.raises(ExportError, match="too large"):
        render_frame(p, 0.5)
    assert not list(tmp_path.glob("*.part*"))


@pytest.mark.slow
def test_rotated_phone_video_is_not_stretched(media):
    # The rotated file must frame exactly like the same picture already turned upright by plain ffmpeg.
    def frame(name):
        p = Project()
        clip = clip_from_file(media[name])
        clip.out = 2.0
        p.clips.append(clip)
        return np.asarray(Image.open(io.BytesIO(render_frame(p, 1.0, 540))).convert("RGB"), dtype=np.int16)

    rotated, upright = frame("rotated"), frame("upright")
    assert rotated.shape == upright.shape
    assert np.abs(rotated - upright).mean() < 2  # measured 0.35 fixed, 7.7 stretched


@pytest.mark.parametrize("accent", ["yellow", "#12345", None])
def test_bad_accent_is_an_export_error(monkeypatch, tmp_path, accent):
    p = fake_ffmpeg(monkeypatch, tmp_path, "exit 1\n")
    with pytest.raises(ExportError, match="accent"):
        export(p, tmp_path / "x.mp4", accent=accent)
    with pytest.raises(ExportError, match="accent"):
        render_frame(p, 0.5, accent=accent)


def test_missing_ffmpeg_is_an_export_error(monkeypatch, tmp_path):
    p = fake_ffmpeg(monkeypatch, tmp_path, "exit 1\n")
    monkeypatch.setattr("reelcut.export.FFMPEG", str(tmp_path / "no-such-ffmpeg"))
    with pytest.raises(ExportError, match="no-such-ffmpeg"):
        render_frame(p, 0.5)
    with pytest.raises(ExportError, match="no-such-ffmpeg"):
        export(p, tmp_path / "x.mp4", encoders=("libx264",))


def test_part_file_gets_the_umask_default_mode_not_0600(tmp_path):
    import stat as _stat

    from reelcut.core.projectfile import current_umask
    from reelcut.export import _part_path

    part = _part_path(str(tmp_path / "new.mp4"))
    assert _stat.S_IMODE(os.stat(part).st_mode) == 0o666 & ~current_umask()


def test_part_file_keeps_an_existing_outputs_mode(tmp_path):
    import stat as _stat

    from reelcut.export import _part_path

    out = tmp_path / "old.mp4"
    out.write_bytes(b"x")
    os.chmod(out, 0o640)
    part = _part_path(str(out))
    assert _stat.S_IMODE(os.stat(part).st_mode) == 0o640


def test_current_umask_matches_os_umask():
    from reelcut.core.projectfile import current_umask

    mask = os.umask(0)
    os.umask(mask)
    assert current_umask() == mask


@pytest.mark.parametrize("width", [541, 100, 2160, 0])
def test_bad_export_width_is_an_export_error(tmp_path, width):
    with pytest.raises(ExportError, match="width"):
        export(Project(), tmp_path / "o.mp4", width=width)


@pytest.mark.slow
def test_draft_width_export(media, tmp_path):
    p = base_project(media)
    result = export(p, tmp_path / "draft.mp4", width=540)
    info = probe(result.output)
    assert (info.width, info.height) == (540, 960)
    assert info.duration == pytest.approx(timeline.duration(p), abs=0.15)
