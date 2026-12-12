import json
import shutil
import subprocess
from pathlib import Path

import pytest

from reelcut.cli import main
from reelcut.core.model import Clip, Project
from reelcut.studio import api_media, commands, settings as settings_mod, words
from reelcut.studio.settings import Settings, load_settings, save_settings, whisper_model
from reelcut.studio.thumbs import kind_of, make_thumb, thumb_path


# ── settings ──

def test_default_settings(studio):
    s = load_settings(studio)
    assert (s.slots, s.default_platforms, s.whisper_language) == (["09:00", "12:30", "19:00"], ["instagram"], "auto")
    assert s.postiz.base_url == "https://api.postiz.com/public/v1"


def test_settings_are_private(studio):
    s = load_settings(studio)
    s.postiz.api_key = "secret"
    save_settings(studio, s)
    path = studio / "settings.json"
    assert path.stat().st_mode & 0o777 == 0o600
    assert load_settings(studio).postiz.api_key == "secret"


@pytest.mark.parametrize("change", [{"slots": ["25:00"]}, {"slots": []}, {"whisper_language": "English!"},
                                    {"postiz": {"base_url": "http://example.com"}}, {"default_platforms": ["myspace"]}])
def test_bad_settings(change):
    with pytest.raises(ValueError):
        Settings.model_validate(change)


def test_slots_are_sorted_and_unique():
    assert Settings.model_validate({"slots": ["19:00", "09:00", "19:00"]}).slots == ["09:00", "19:00"]


def test_whisper_model_discovery(tmp_path, monkeypatch):
    first, second = tmp_path / "missing.bin", tmp_path / "ggml-base.en.bin"
    second.write_bytes(b"m")
    monkeypatch.setattr(settings_mod, "WHISPER_CANDIDATES", (str(first), str(second)))
    assert settings_mod.discover_whisper_model() == str(second)
    assert whisper_model(Settings()) == str(second)
    assert whisper_model(Settings(whisper_model="/my/model.bin")) == "/my/model.bin"
    monkeypatch.setattr(settings_mod, "WHISPER_CANDIDATES", (str(first),))
    assert whisper_model(Settings()) is None


# ── whisper ──

WHISPER_JSON = {"transcription": [
    {"offsets": {"from": 0, "to": 320}, "text": " Hello"},
    {"offsets": {"from": 320, "to": 330}, "text": ","},
    {"offsets": {"from": 330, "to": 400}, "text": " [BLANK_AUDIO]"},
    {"offsets": {"from": 400, "to": 800}, "text": " world"},
    {"offsets": {"from": 800, "to": 800}, "text": " "},
]}


def test_parse_whisper_json():
    assert words.parse_whisper_json(WHISPER_JSON) == [
        {"text": "Hello,", "start": 0.0, "end": 0.33}, {"text": "world", "start": 0.4, "end": 0.8}]


def test_whisper_args():
    args = words.whisper_args("/m/ggml-base.bin", "a.wav", "out", "auto", 4)
    assert args[:2] == ["whisper-cli", "-m"] and args[args.index("-l") + 1] == "auto"
    assert "-ml" in args and "-sow" in args and "-oj" in args and args[args.index("-of") + 1] == "out"
    en = words.whisper_args("/m/ggml-small.en.bin", "a.wav", "out", "auto", 4)
    assert en[en.index("-l") + 1] == "en"


class FakeRun:
    """Stands in for subprocess.run: ffmpeg succeeds, whisper writes WHISPER_JSON."""

    def __init__(self, whisper_code=0, stderr=""):
        self.calls = []
        self.whisper_code = whisper_code
        self.stderr = stderr

    def __call__(self, cmd, **kw):
        assert kw.get("timeout"), "every subprocess call needs a timeout"
        self.calls.append(cmd)
        if cmd[0] == "whisper-cli" and self.whisper_code == 0:
            Path(cmd[cmd.index("-of") + 1] + ".json").write_text(json.dumps(WHISPER_JSON))
        code = self.whisper_code if cmd[0] == "whisper-cli" else 0
        return subprocess.CompletedProcess(cmd, code, "", self.stderr)


@pytest.fixture
def ws(studio, media, tmp_path):
    shutil.copy(media["landscape"], studio / "media/landscape.mp4")
    shutil.copy(media["portrait"], studio / "media/portrait.mp4")
    shutil.copy(media["photo"], studio / "media/photo.png")
    model = tmp_path / "ggml-base.bin"
    model.write_bytes(b"m")
    s = load_settings(studio)
    save_settings(studio, s.model_copy(update={"whisper_model": str(model)}))
    return studio


def test_transcribe_media_writes_a_sidecar(ws):
    run = FakeRun()
    sidecar = words.transcribe_media(ws, "landscape.mp4", load_settings(ws), run=run)
    assert sidecar == ws / "media/landscape.mp4.words.json"
    data = json.loads(sidecar.read_text())
    assert (data["version"], data["source"], data["model"]) == (1, "landscape.mp4", "ggml-base.bin")
    assert [w["text"] for w in data["words"]] == ["Hello,", "world"]
    assert [c[0] for c in run.calls] == ["ffmpeg", "whisper-cli"]


def test_transcribe_needs_a_model(ws, monkeypatch):
    monkeypatch.setattr(settings_mod, "WHISPER_CANDIDATES", ())
    with pytest.raises(words.TranscribeError, match="No speech model"):
        words.transcribe_media(ws, "landscape.mp4", Settings(), run=FakeRun())


def test_transcribe_failure_is_reported(ws):
    with pytest.raises(words.TranscribeError, match="Transcription failed: bad model"):
        words.transcribe_media(ws, "landscape.mp4", load_settings(ws), run=FakeRun(whisper_code=1, stderr="bad model"))


def test_transcribe_refuses_silent_or_missing_media(ws):
    with pytest.raises(words.TranscribeError, match="no sound"):
        words.transcribe_media(ws, "photo.png", load_settings(ws), run=FakeRun())
    with pytest.raises(words.TranscribeError, match="doesn't exist"):
        words.transcribe_media(ws, "nope.mp4", load_settings(ws), run=FakeRun())


def test_map_words_follows_the_cut():
    a = Clip("/a.mp4", in_=1.0, out=3.0, source_duration=10.0, id="clip_0")
    b = Clip("/b.mp4", in_=0.0, out=4.0, speed=2.0, source_duration=10.0, id="clip_1")
    mute = Clip("/c.mp4", in_=0.0, out=1.0, audio=False, source_duration=10.0, id="clip_2")
    p = Project()
    p.clips.extend([a, b, mute])
    sidecars = {
        "/a.mp4": [{"text": "early", "start": 0.5, "end": 0.9}, {"text": "in", "start": 1.5, "end": 2.0},
                   {"text": "late", "start": 3.5, "end": 4.0}],
        "/b.mp4": [{"text": "fast", "start": 1.0, "end": 2.0}],
        "/c.mp4": [{"text": "muted", "start": 0.1, "end": 0.2}],
    }
    assert words.map_words(p, sidecars) == [
        {"text": "in", "start": 0.5, "end": 1.0}, {"text": "fast", "start": 2.5, "end": 3.0}]


def test_transcribe_reel(ws):
    folder = ws / "reels/demo"
    folder.mkdir(parents=True)
    (folder / "spec.json").write_text(json.dumps({
        "title": "Demo", "captions": {"source": "words.json"},
        "clips": [{"file": "landscape.mp4", "end": 2.0}, {"file": "portrait.mp4", "end": 2.0}]}))
    run = FakeRun()
    seen = []
    n = words.transcribe_reel(ws, "demo", load_settings(ws), run=run, progress=seen.append)
    data = json.loads((folder / "words.json").read_text())
    assert n == 4 and [w["start"] for w in data["words"]] == [0.0, 0.4, 2.0, 2.4]
    assert seen and len([c for c in run.calls if c[0] == "whisper-cli"]) == 2
    run2 = FakeRun()
    words.transcribe_reel(ws, "demo", load_settings(ws), run=run2)
    assert run2.calls == []  # sidecars are reused
    words.transcribe_reel(ws, "demo", load_settings(ws), run=run2, force=True)
    assert len(run2.calls) == 4


def test_transcribe_reel_without_sound(ws):
    folder = ws / "reels/demo"
    folder.mkdir(parents=True)
    (folder / "spec.json").write_text(json.dumps({"title": "Demo", "clips": [{"file": "photo.png", "end": 2.0}]}))
    with pytest.raises(words.TranscribeError, match="no sound"):
        words.transcribe_reel(ws, "demo", load_settings(ws), run=FakeRun())


# ── silences ──

LOG = """[silencedetect @ 0x1] silence_start: 0.5
[silencedetect @ 0x1] silence_end: 1.25 | silence_duration: 0.75
[silencedetect @ 0x1] silence_start: 3.6
"""


def test_parse_silences_and_keep_ranges():
    silences = words.parse_silences(LOG, 4.0)
    assert silences == [(0.5, 1.25), (3.6, 4.0)]
    assert words.keep_ranges(silences, 4.0) == [(0.0, 0.5), (1.25, 3.6)]
    assert words.keep_ranges([(0.0, 0.05)], 1.0) == [(0.05, 1.0)]


def test_find_silences_writes_a_sidecar(ws):
    run = FakeRun(stderr=LOG)
    sidecar = words.find_silences(ws, "landscape.mp4", run=run)
    data = json.loads(sidecar.read_text())
    assert data["silences"][0] == [0.5, 1.25] and data["silences"][1][0] == 3.6  # runs to the file's end
    assert data["keep"] == [[0.0, 0.5], [1.25, 3.6]]
    assert "silencedetect=n=-35dB:d=0.4" in " ".join(run.calls[0])


# ── thumbnails ──

def test_kinds():
    assert [kind_of(Path(n)) for n in ("a.MP4", "b.png", "c.m4a", "d.txt")] == ["video", "image", "audio", "other"]


def test_thumbnail_is_made_once(ws):
    out = make_thumb(ws, ws / "media/photo.png")
    assert out == thumb_path(ws, ws / "media/photo.png") and out.read_bytes()[:2] == b"\xff\xd8"
    assert make_thumb(ws, ws / "media/photo.png", run=lambda *a, **k: pytest.fail("made twice")) == out
    assert make_thumb(ws, ws / "media/landscape.mp4.words.json") is None


# ── API ──

def test_media_list(ws, client):
    (ws / "media/landscape.mp4.words.json").write_text(json.dumps({"version": 1, "words": [{"text": "hi", "start": 0, "end": 1}]}))
    (ws / "media/.hidden.mp4").write_bytes(b"x")
    status, data = client.get("/api/media")
    assert status == 200
    files = {f["rel"]: f for f in data["files"]}
    assert set(files) == {"landscape.mp4", "portrait.mp4", "photo.png"}
    assert files["landscape.mp4"]["words"] == {"count": 1, "preview": "hi"}
    assert files["landscape.mp4"]["duration"] == pytest.approx(4.0, abs=0.1)
    assert files["photo.png"]["thumb"] == "/thumb?rel=photo.png"
    assert data["model_in_use"].endswith("ggml-base.bin")


def test_thumb_route(ws, client):
    status, body = client.get("/thumb?rel=photo.png")
    assert status == 200 and body[:2] == b"\xff\xd8"
    assert client.get("/thumb?rel=../settings.json")[0] == 400


def test_transcribe_routes(ws, client, monkeypatch):
    side = ws / "media/landscape.mp4.words.json"

    def fake_media(root, rel, settings):
        side.write_text(json.dumps({"version": 1, "words": [{"text": "a", "start": 0, "end": 1}]}))
        return side

    monkeypatch.setattr(api_media, "transcribe_media", fake_media)
    job = client.wait_job(client.post("/api/media/transcribe", {"rel": "landscape.mp4"})[1]["job"]["id"])
    assert job["status"] == "done" and job["result"]["words"] == 1
    assert client.post("/api/media/transcribe", {"rel": "../x"})[0] == 400

    (ws / "reels/demo").mkdir(parents=True)
    (ws / "reels/demo/spec.json").write_text(json.dumps({"title": "Demo"}))
    monkeypatch.setattr(api_media, "transcribe_reel", lambda root, slug, settings, progress, force: 7)
    job = client.wait_job(client.post("/api/reel/transcribe", {"slug": "demo"})[1]["job"]["id"])
    assert job["result"]["words"] == 7


def test_silences_route(ws, client, monkeypatch):
    side = ws / "media/landscape.mp4.silences.json"
    side.write_text(json.dumps({"silences": [[0, 1]], "keep": [[1, 4]]}))
    monkeypatch.setattr(api_media, "find_silences", lambda root, rel, threshold_db, min_silence: side)
    job = client.wait_job(client.post("/api/media/silences", {"rel": "landscape.mp4"})[1]["job"]["id"])
    assert job["result"]["silences"] == 1
    assert client.post("/api/media/silences", {"rel": "landscape.mp4", "threshold_db": 10})[0] == 400


def test_whisper_setting_route(ws, client, tmp_path):
    assert client.post("/api/settings/whisper", {"model": str(tmp_path / "nope.bin")})[0] == 400
    model = tmp_path / "ggml-small.en.bin"
    model.write_bytes(b"m")
    status, data = client.post("/api/settings/whisper", {"model": str(model), "language": "en"})
    assert status == 200 and data["model_in_use"] == str(model)
    assert load_settings(ws).whisper_language == "en"


# ── CLI ──

def test_cli_transcribe_and_silences(ws, monkeypatch, capsys, tmp_path):
    (ws / "reels/demo").mkdir(parents=True)
    (ws / "reels/demo/spec.json").write_text(json.dumps({"title": "Demo"}))
    monkeypatch.setattr(commands, "transcribe_reel", lambda root, slug, settings, force: 3)
    assert main(["transcribe", "demo"]) == 0
    assert "3 words" in capsys.readouterr().out
    monkeypatch.setattr(commands, "transcribe_media", lambda root, rel, settings: ws / "media" / f"{rel}.words.json")
    assert main(["transcribe", str(ws / "media/landscape.mp4")]) == 0
    assert "landscape.mp4.words.json" in capsys.readouterr().out
    outside = tmp_path / "outside.mp4"
    outside.write_bytes(b"x")
    assert main(["transcribe", str(outside)]) == 1
    assert "not inside" in capsys.readouterr().err
    monkeypatch.setattr(commands, "find_silences", lambda root, rel, threshold_db, min_silence: ws / "media/x.silences.json")
    assert main(["silences", "landscape.mp4", "--db", "-40"]) == 0


@pytest.mark.slow
def test_real_whisper_runs(ws, media):
    model = settings_mod.discover_whisper_model()
    if not shutil.which("whisper-cli") or not model:
        pytest.skip("whisper-cli or a model is missing")
    s = load_settings(ws).model_copy(update={"whisper_model": model})
    sidecar = words.transcribe_media(ws, "landscape.mp4", s)
    assert isinstance(json.loads(sidecar.read_text())["words"], list)  # a sine tone: words may be empty


# ── fix round 1 ──

def test_media_list_skips_links_that_leave_media(ws, client, tmp_path):
    outside = tmp_path / "elsewhere.mp4"
    outside.write_bytes(b"x")
    (ws / "media/link.mp4").symlink_to(outside)
    status, data = client.get("/api/media")
    assert status == 200
    assert {f["rel"] for f in data["files"]} == {"landscape.mp4", "portrait.mp4", "photo.png"}


def test_contractions_are_one_word():
    data = {"transcription": [
        {"offsets": {"from": 0, "to": 200}, "text": " I"},
        {"offsets": {"from": 200, "to": 400}, "text": " don"},
        {"offsets": {"from": 400, "to": 500}, "text": "'t"},
        {"offsets": {"from": 500, "to": 700}, "text": " know"}]}
    assert [w["text"] for w in words.parse_whisper_json(data)] == ["I", "don't", "know"]


def test_missing_tool_vs_other_os_errors(ws):
    def missing(cmd, **kw):
        raise FileNotFoundError(2, "No such file", "ffmpeg")

    def broken(cmd, **kw):
        raise PermissionError(13, "Permission denied")

    with pytest.raises(words.TranscribeError, match="ffmpeg is not installed"):
        words.transcribe_media(ws, "landscape.mp4", load_settings(ws), run=missing)
    with pytest.raises(words.TranscribeError, match="Permission denied") as e:
        words.transcribe_media(ws, "landscape.mp4", load_settings(ws), run=broken)
    assert "install" not in str(e.value)


def test_transcribe_reel_with_a_link_outside_media(ws, tmp_path, media):
    outside = tmp_path / "out.mp4"
    shutil.copy(media["landscape"], outside)
    (ws / "media/link.mp4").symlink_to(outside)
    folder = ws / "reels/demo"
    folder.mkdir(parents=True)
    (folder / "spec.json").write_text(json.dumps({"title": "Demo", "clips": [{"file": "link.mp4", "end": 2.0}]}))
    with pytest.raises(ValueError, match="not inside media"):  # refused while converting the reel
        words.transcribe_reel(ws, "demo", load_settings(ws), run=FakeRun())


def test_media_folder_is_videos_for_the_default_workspace(tmp_path, monkeypatch):
    from pathlib import Path

    from reelcut.studio import workspace

    home = tmp_path / "home"
    (home / "Videos").mkdir(parents=True)
    root = home / "ReelStudio"
    monkeypatch.setattr(Path, "home", classmethod(lambda cls: home))
    assert workspace.media_dir(root) == root / "media"  # a workspace named with REELCUT_HOME keeps its own media/
    monkeypatch.delenv("REELCUT_HOME")
    assert workspace.media_dir(root) == home / "Videos"
    (home / "Videos/a.mp4").write_bytes(b"x")
    assert workspace.media_path(root, "a.mp4") == home / "Videos/a.mp4"
    with pytest.raises(workspace.WorkspaceError):
        workspace.media_path(root, "../ReelStudio/settings.json")
    monkeypatch.setenv("REELCUT_MEDIA", str(tmp_path / "elsewhere"))
    assert workspace.media_dir(root) == tmp_path / "elsewhere"


def test_media_file_route_serves_videos_and_photos_only(ws, client):
    status, body = client.get("/media/file?rel=photo.png")
    assert status == 200 and body[:4] == b"\x89PNG"
    assert client.get("/media/file?rel=landscape.mp4")[0] == 200
    (ws / "media/notes.txt").write_text("private")
    for rel in ("notes.txt", "ghost.mp4", "../settings.json", ""):
        assert client.get(f"/media/file?rel={rel}")[0] == 400


def test_sidebar_is_newest_first():
    items = [{"rel": r, "kind": "reel", "duration": None, "thumb": None, "audio": None, "modified": m}
             for r, m in (("a.reel", 10.0), ("c.reel", 30.0), ("b.reel", 20.0))]
    assert [f["rel"] for f in api_media.sidebar_items(items)] == ["c.reel", "b.reel", "a.reel"]


def test_sounds_are_the_audio_files_newest_first(ws, client):
    items = [{"rel": r, "kind": k, "duration": 3.0, "thumb": None, "audio": True, "modified": m}
             for r, k, m in (("a.mp3", "audio", 10.0), ("v.mp4", "video", 40.0), ("b.wav", "audio", 30.0))]
    assert [f["rel"] for f in api_media.sound_items(items)] == ["b.wav", "a.mp3"]
    assert not [f for f in api_media.sidebar_items(items) if f["rel"] != "v.mp4"]
    _, data = client.get("/api/media")
    assert {f["rel"] for f in data["sounds"]} == {f["rel"] for f in data["files"] if f["kind"] == "audio"}


def test_storyboard_reels_show_in_media(studio):
    board = studio / "storyboards/my-board"
    (board / "clips").mkdir(parents=True)
    (board / "final-cut.mp4").write_bytes(b"one")
    (board / "clips/scene-1.mp4").write_bytes(b"clip")
    api_media.link_storyboard_videos(studio)
    rels = [api_media.media_rel(studio, p) for p in api_media.media_files(studio)]
    assert "storyboards/my-board/final-cut.mp4" in rels
    assert not any("scene-1" in r for r in rels)  # only finished reels, never the scene clips
    (board / "final-cut.mp4").unlink()
    (board / "final-cut.mp4").write_bytes(b"a new cut")  # rebuilt as a new file: Media follows
    api_media.link_storyboard_videos(studio)
    assert (api_media.media_dir(studio) / "storyboards/my-board/final-cut.mp4").read_bytes() == b"a new cut"


def test_remix_results_show_in_media(studio):
    remix = studio / "storyboards/my-board/remix"
    (remix / "watch").mkdir(parents=True)
    (remix / "genjutsu-1080p.mp4").write_bytes(b"result")
    (remix / "source-cut.mp4").write_bytes(b"cut")
    (remix / "watch/small.mp4").write_bytes(b"small")
    api_media.link_storyboard_videos(studio)
    rels = [api_media.media_rel(studio, p) for p in api_media.media_files(studio)]
    assert "storyboards/my-board/remix/genjutsu-1080p.mp4" in rels
    assert not any("source-cut" in r or "small" in r for r in rels)  # the cut it was made from and work files stay out


def test_scrub_copy_has_only_keyframes(ws):
    from reelcut.studio.thumbs import make_scrub

    out = make_scrub(ws, ws / "media/portrait.mp4")
    probe = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v", "-show_entries", "frame=key_frame", "-of", "csv=p=0", str(out)],
                           capture_output=True, text=True, check=True).stdout.split()
    assert len(probe) > 5 and set(probe) == {"1"}  # any frame shows without decoding the ones before it
    streams = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "stream=codec_type", "-of", "csv=p=0", str(out)],
                             capture_output=True, text=True, check=True).stdout.split()
    assert streams == ["video"]
    assert make_scrub(ws, ws / "media/portrait.mp4", run=lambda *a, **k: pytest.fail("made twice")) == out
    assert make_scrub(ws, ws / "media/photo.png") is None
