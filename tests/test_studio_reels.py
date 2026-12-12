import json
import os
import shutil
import time

import pytest

from reelcut.studio import agents, api_reels
from reelcut.studio.render import RenderResult
from reelcut.studio.spec import ReelSpec, load_spec, revisions

SPEC = {"title": "Demo", "platform": "instagram",
        "clips": [{"file": "landscape.mp4", "end": 2.0}, {"file": "portrait.mp4", "end": 2.0}],
        "texts": [{"text": "Hook", "at": 0.0, "duration": 1.5, "size": 80}],
        "post": {"caption": "Hello", "hashtags": ["#demo"]}}


@pytest.fixture
def ws(studio, media):
    shutil.copy(media["landscape"], studio / "media/landscape.mp4")
    shutil.copy(media["portrait"], studio / "media/portrait.mp4")
    folder = studio / "reels/demo"
    folder.mkdir(parents=True)
    (folder / "spec.json").write_text(json.dumps(SPEC))
    return studio


def test_empty_list(client):
    status, data = client.get("/api/reels")
    assert status == 200 and data["reels"] == [] and isinstance(data["agents"], list)


def test_list_and_detail(ws, client):
    _, data = client.get("/api/reels")
    (r,) = data["reels"]
    assert (r["slug"], r["title"], r["status"], r["errors"], r["poster"], r["video"]) == (
        "demo", "Demo", "linted", 0, None, None)
    status, d = client.get("/api/reel?slug=demo")
    assert status == 200
    assert d["spec"]["texts"][0]["text"] == "Hook"
    assert d["caption_text"] == "Hello\n\n#demo"
    assert d["safe"] == pytest.approx({"left": 40 / 1080, "top": 220 / 1920, "right": 950 / 1080, "bottom": 1500 / 1920})
    assert (d["revisions"], d["has_words"], d["issues"]) == (0, False, [])


def test_bad_slug_and_missing_reel(ws, client):
    assert client.get("/api/reel?slug=../x")[0] == 400
    assert client.get("/api/reel?slug=ghost")[0] == 400


def test_broken_spec_shows_as_broken(ws, client):
    (ws / "reels/demo/spec.json").write_text("{nope")
    _, data = client.get("/api/reels")
    assert data["reels"][0]["status"] == "broken" and data["reels"][0]["spec_error"]


def test_rendered_and_stale(ws, client):
    out = ws / "reels/demo/out"
    out.mkdir()
    (out / "reel.mp4").write_bytes(b"x")
    (out / "poster.jpg").write_bytes(b"x")
    r = client.get("/api/reels")[1]["reels"][0]
    assert r["status"] == "rendered" and r["video"].startswith("/files/reels/demo/out/reel.mp4?v=")
    assert r["poster"].startswith("/files/reels/demo/out/poster.jpg?v=")
    later = time.time() + 5
    os.utime(ws / "reels/demo/spec.json", (later, later))
    r = client.get("/api/reels")[1]["reels"][0]
    assert (r["status"], r["stale"]) == ("linted", True)


def test_draft_only_video(ws, client):
    out = ws / "reels/demo/out"
    out.mkdir()
    (out / "draft.mp4").write_bytes(b"x")
    r = client.get("/api/reels")[1]["reels"][0]
    assert r["video"].startswith("/files/reels/demo/out/draft.mp4") and r["is_draft"] is True


def test_patch_saves_with_a_revision(ws, client):
    status, data = client.post("/api/reel/patch", {"slug": "demo", "path": "texts.0.text", "value": "New hook"})
    assert status == 200 and data["issues"] == []
    assert load_spec(ws / "reels/demo/spec.json").texts[0].text == "New hook"
    assert len(revisions(ws / "reels/demo")) == 1


@pytest.mark.parametrize("path,value", [
    ("clips.0.file", "other.mp4"),       # not editable here
    ("texts.0.size", 999),               # out of range
    ("texts.5.text", "x"),               # no such text
    ("music.volume", 0.5),               # the reel has no music
    ("__class__", 1),
])
def test_bad_patches_change_nothing(ws, client, path, value):
    before = (ws / "reels/demo/spec.json").read_text()
    assert client.post("/api/reel/patch", {"slug": "demo", "path": path, "value": value})[0] == 400
    assert (ws / "reels/demo/spec.json").read_text() == before


def test_patch_spec_hashtags_and_numbers():
    spec = ReelSpec.model_validate(SPEC)
    assert api_reels.patch_spec(spec, "post.hashtags", "a, #b c").post.hashtags == ["#a", "#b", "#c"]
    assert api_reels.patch_spec(spec, "clips.1.end", 1.5).clips[1].end == 1.5
    assert api_reels.patch_spec(spec, "title", "New").title == "New"


def test_render_runs_as_a_job(ws, client, monkeypatch):
    seen = {}

    def fake(root, slug, *, draft, progress, timeout):
        seen.update(slug=slug, draft=draft)
        progress(0.5)
        return RenderResult(True, [], ["w"], str(root / "reels/demo/out/draft.mp4"))

    monkeypatch.setattr(api_reels, "render_reel", fake)
    status, data = client.post("/api/reel/render", {"slug": "demo", "draft": True})
    assert status == 200
    job = client.wait_job(data["job"]["id"])
    assert job["status"] == "done" and job["result"]["warnings"] == ["w"]
    assert seen == {"slug": "demo", "draft": True}


def test_failed_render_job(ws, client, monkeypatch):
    monkeypatch.setattr(api_reels, "render_reel",
                        lambda root, slug, **kw: RenderResult(False, ["clips[0].file: missing"], []))
    job = client.wait_job(client.post("/api/reel/render", {"slug": "demo"})[1]["job"]["id"])
    assert (job["status"], job["message"]) == ("failed", "clips[0].file: missing")


@pytest.fixture
def launched(monkeypatch):
    calls = []
    monkeypatch.setattr(agents.shutil, "which", lambda name: f"/usr/bin/{name}")
    monkeypatch.setattr(agents.subprocess, "Popen", lambda cmd, **kw: calls.append((cmd, kw)))
    return calls


def test_revise_with_an_agent(ws, client, launched):
    assert client.post("/api/reel/agent", {"slug": "demo", "agent": "codex", "note": "shorter hook"})[0] == 200
    (cmd, kw), = launched
    assert cmd[:4] == ["omarchy-agent", "--agent", "codex", "--prompt"]
    assert "reels/demo/spec.json: shorter hook" in cmd[4] and agents.REELCUT in cmd[4]
    assert kw["cwd"] == ws and kw["start_new_session"] is True


def test_new_reel_with_an_agent(ws, client, launched):
    assert client.post("/api/agent", {"task": "new", "agent": "claude", "brief": "coffee hacks"})[0] == 200
    assert "make a new reel: coffee hacks" in launched[0][0][4]


def test_unknown_agent_is_refused(ws, client, launched):
    assert client.post("/api/reel/agent", {"slug": "demo", "agent": "gpt"})[0] == 400
    assert client.post("/api/agent", {"task": "dance", "agent": "claude"})[0] == 400
    assert launched == []


def test_open_folder(ws, client, launched):
    assert client.post("/api/reel/open", {"slug": "demo"})[0] == 200
    assert launched[0][0] == ["xdg-open", str(ws / "reels/demo")]


def test_prompts_name_the_reelcut_command():
    assert agents.REELCUT.startswith("uv run --project ") and agents.REELCUT.endswith(" reelcut")
    assert "reelcut lint demo" in agents.prompt("revise", slug="demo").replace(agents.REELCUT, "reelcut")
    with pytest.raises(ValueError):
        agents.prompt("revise", slug="../x")


def _clips(ws):
    return [(c.file, c.start, c.end) for c in load_spec(ws / "reels/demo/spec.json").clips]


def test_clips_add_appends_and_inserts(ws, client, media):
    shutil.copy(media["photo"], ws / "media/photo.png")
    status, data = client.post("/api/reel/clips", {"slug": "demo", "op": "add", "file": "photo.png"})
    assert status == 200 and data["ok"] and isinstance(data["issues"], list)
    assert _clips(ws)[-1] == ("photo.png", 0.0, 3.0)  # a photo gets 3 s
    assert client.post("/api/reel/clips", {"slug": "demo", "op": "add", "file": "landscape.mp4", "index": 0})[0] == 200
    clips = _clips(ws)
    assert clips[0] == ("landscape.mp4", 0.0, 4.0)  # the whole 4 s fixture
    assert len(clips) == 4 and len(revisions(ws / "reels/demo")) == 2


def test_clips_add_uses_the_whole_video(ws, client, monkeypatch):
    from reelcut.media import MediaInfo

    info = MediaInfo(path="x", duration=42.0, width=720, height=1280, has_video=True, has_audio=True, still=False,
                     video_codec="h264", audio_codec="aac", sample_rate=48000, channels=2)
    monkeypatch.setattr(api_reels, "cached_probe", lambda path: info)
    assert client.post("/api/reel/clips", {"slug": "demo", "op": "add", "file": "portrait.mp4"})[0] == 200
    assert _clips(ws)[-1] == ("portrait.mp4", 0.0, 42.0)


def test_clips_move_and_remove(ws, client):
    assert client.post("/api/reel/clips", {"slug": "demo", "op": "move", "from": 0, "to": 1})[0] == 200
    assert [c[0] for c in _clips(ws)] == ["portrait.mp4", "landscape.mp4"]
    assert client.post("/api/reel/clips", {"slug": "demo", "op": "remove", "index": 0})[0] == 200
    assert [c[0] for c in _clips(ws)] == ["landscape.mp4"]


@pytest.mark.parametrize("body", [
    {"op": "add", "file": "../secret.mp4"},            # outside media/
    {"op": "add", "file": "/etc/passwd"},
    {"op": "add", "file": "ghost.mp4"},                # missing file
    {"op": "add", "file": "landscape.mp4", "index": 3},
    {"op": "add", "file": "landscape.mp4", "index": -1},
    {"op": "add"},
    {"op": "move", "from": 0, "to": 2},
    {"op": "move", "from": -1, "to": 0},
    {"op": "move", "from": "0", "to": 1},
    {"op": "remove", "index": 2},
    {"op": "remove"},
    {"op": "explode"},
])
def test_clips_errors_change_nothing(ws, client, body):
    before = (ws / "reels/demo/spec.json").read_text()
    assert client.post("/api/reel/clips", {"slug": "demo", **body})[0] == 400
    assert (ws / "reels/demo/spec.json").read_text() == before
    assert revisions(ws / "reels/demo") == []


def test_clips_unknown_reel_and_bad_slug(ws, client):
    assert client.post("/api/reel/clips", {"slug": "ghost", "op": "remove", "index": 0})[0] == 400
    assert client.post("/api/reel/clips", {"slug": "../x", "op": "remove", "index": 0})[0] == 400


def test_new_reel_from_a_media_file(ws, client, media):
    shutil.copy(media["landscape"], ws / "media/My Clip (2).mp4")
    status, data = client.post("/api/reel/new", {"file": "My Clip (2).mp4"})
    assert status == 200 and data["slug"] == "my-clip-2"
    spec = load_spec(ws / "reels/my-clip-2/spec.json")
    assert [(c.file, c.start, c.end) for c in spec.clips] == [("My Clip (2).mp4", 0.0, 4.0)]  # the whole video
    assert client.post("/api/reel/new", {"file": "My Clip (2).mp4"})[1]["slug"] == "my-clip-2-2"  # never overwrites
    assert client.post("/api/reel/new", {"file": "landscape.mp4"})[1]["slug"] == "landscape"


def test_new_reel_uses_the_whole_video(ws, client, monkeypatch):
    from reelcut.media import MediaInfo

    info = MediaInfo(path="x", duration=42.0, width=720, height=1280, has_video=True, has_audio=True, still=False,
                     video_codec="h264", audio_codec="aac", sample_rate=48000, channels=2)
    monkeypatch.setattr(api_reels, "cached_probe", lambda path: info)
    slug = client.post("/api/reel/new", {"file": "portrait.mp4"})[1]["slug"]
    assert load_spec(ws / f"reels/{slug}/spec.json").clips[0].end == 42.0


@pytest.mark.parametrize("file", ["ghost.mp4", "../spec.json", "", None])
def test_new_reel_refuses_bad_files(ws, client, file):
    assert client.post("/api/reel/new", {"file": file})[0] == 400
    assert sorted(p.name for p in (ws / "reels").iterdir()) == ["demo"]


def _project(ws, name="cuts/old.reel"):
    """An old Reelcut project next to its media: two usable clips, one outside the media folder, one missing."""
    file = ws / "media" / name
    file.parent.mkdir(parents=True, exist_ok=True)
    file.write_text(json.dumps({"version": 1, "clips": [
        {"path": "../landscape.mp4", "in": 0.5, "out": 2.0, "speed": 1, "zoom": 1, "panX": 0, "panY": 0, "motion": "none",
         "audio": False},
        {"path": "../portrait.mp4", "in": 0, "out": 1.5, "motion": "not-a-motion"},
        {"path": "../../../etc/passwd", "in": 0, "out": 1},
        {"path": "gone.mp4", "in": 0, "out": 1}]}))
    return name


def test_dropping_a_project_adds_its_clips(ws, client):
    before = _clips(ws)
    status, _ = client.post("/api/reel/clips", {"slug": "demo", "op": "add", "file": _project(ws), "index": 0})
    assert status == 200
    clips = load_spec(ws / "reels/demo/spec.json").clips
    assert [(c.file, c.start, c.end) for c in clips[:2]] == [("landscape.mp4", 0.5, 2.0), ("portrait.mp4", 0.0, 1.5)]
    assert clips[0].volume == 0.0 and clips[1].motion == "none"  # muted stays muted; an unknown setting is dropped
    assert _clips(ws)[2:] == before


def test_new_reel_from_a_project(ws, client):
    status, data = client.post("/api/reel/new", {"file": _project(ws)})
    assert status == 200 and data["slug"] == "old"
    assert len(load_spec(ws / "reels/old/spec.json").clips) == 2


def test_a_project_with_nothing_usable_is_refused(ws, client):
    (ws / "media/empty.reel").write_text(json.dumps({"clips": [{"path": "gone.mp4", "in": 0, "out": 1}]}))
    (ws / "media/junk.reel").write_text("not json")
    for file in ("empty.reel", "junk.reel", "nope.reel"):
        assert client.post("/api/reel/new", {"file": file})[0] == 400
    assert not (ws / "reels/empty").exists()


def test_media_list_marks_projects(ws, client):
    _project(ws, "old.reel")
    files = {f["rel"]: f for f in client.get("/api/media")[1]["files"]}
    assert files["old.reel"]["kind"] == "reel" and files["landscape.mp4"]["kind"] == "video"
    assert isinstance(files["landscape.mp4"]["audio"], bool) and files["old.reel"]["audio"] is None


def test_clips_trim_stays_inside_the_file(ws, client):
    assert client.post("/api/reel/clips", {"slug": "demo", "op": "trim", "index": 0, "start": 1.0, "end": 2.5})[0] == 200
    assert _clips(ws)[0][1:] == (1.0, 2.5)
    # Past the end of the 4 s file and before its start: held at the file's edges.
    assert client.post("/api/reel/clips", {"slug": "demo", "op": "trim", "index": 0, "start": -3, "end": 99})[0] == 200
    assert _clips(ws)[0][1:] == (0.0, 4.0)
    status, _ = client.post("/api/reel/clips", {"slug": "demo", "op": "trim", "index": 0, "start": 2.0, "end": 2.0})
    assert status >= 400 and _clips(ws)[0][1:] == (0.0, 4.0)
    assert client.post("/api/reel/clips", {"slug": "demo", "op": "trim", "index": 0, "start": "1"})[0] >= 400


def test_clips_split_makes_two_halves(ws, client):
    before = _clips(ws)
    file, start, end = before[0]
    cut = round((start + end) / 2, 3)
    assert client.post("/api/reel/clips", {"slug": "demo", "op": "split", "index": 0, "at": cut})[0] == 200
    after = _clips(ws)
    assert after[:2] == [(file, start, cut), (file, cut, end)] and after[2:] == before[1:]
    status, data = client.post("/api/reel/clips", {"slug": "demo", "op": "split", "index": 0, "at": start})
    assert status >= 400 and "playhead" in data["errors"][0] and _clips(ws) == after


def test_peaks_of_a_file_with_and_without_sound(ws, client, media):
    shutil.copy(media["silent"], ws / "media/silent.mp4")
    status, data = client.get("/api/media/peaks?rel=landscape.mp4")
    assert status == 200 and data["rate"] == 50 and 190 <= len(data["peaks"]) <= 210  # 4 s of a sine tone
    assert all(0 <= p <= 100 for p in data["peaks"]) and max(data["peaks"]) > 20
    assert list((ws / ".cache/peaks").glob("*.json"))  # kept for the next look
    assert client.get("/api/media/peaks?rel=silent.mp4")[1]["peaks"] == []


def test_dropping_a_reel_adds_its_video_as_a_clip(ws, client, media):
    other = ws / "reels/other"
    other.mkdir()
    (other / "spec.json").write_text(json.dumps(SPEC))
    status, data = client.post("/api/reel/clips", {"slug": "demo", "op": "add", "reel": "other", "index": 0})
    assert status == 400 and "render it first" in json.dumps(data)
    (other / "out").mkdir()
    shutil.copy(media["portrait"], other / "out/reel.mp4")
    status, _ = client.post("/api/reel/clips", {"slug": "demo", "op": "add", "reel": "other", "index": 0})
    assert status == 200
    clips = load_spec(ws / "reels/demo/spec.json").clips
    assert [c.file for c in clips] == ["reels/other.mp4", "landscape.mp4", "portrait.mp4"]
    assert (ws / "media/reels/other.mp4").is_file()


def test_music_is_set_from_a_sound_and_taken_off(ws, client, media):
    shutil.copy(media["song"], ws / "media/song.m4a")
    status, data = client.post("/api/reel/music", {"slug": "demo", "file": "song.m4a"})
    assert status == 200 and data["music"]["file"] == "song.m4a" and data["music"]["start"] == 0
    client.post("/api/reel/patch", {"slug": "demo", "path": "music.volume", "value": 0.8})
    assert client.post("/api/reel/music", {"slug": "demo", "file": "song.m4a"})[1]["music"]["volume"] == 0.8  # the volume stays
    for bad in ("landscape.mp4", "ghost.mp3", "../settings.json"):
        assert client.post("/api/reel/music", {"slug": "demo", "file": bad})[0] == 400
    assert client.post("/api/reel/music", {"slug": "demo"})[1]["music"] is None
    assert client.get("/api/reel?slug=demo")[1]["spec"]["music"] is None


def test_a_render_of_other_clips_is_outdated(ws, client):
    import os
    out = ws / "reels/demo/out"
    out.mkdir()
    (out / "draft.mp4").write_bytes(b"old render")
    spec = ws / "reels/demo/spec.json"
    os.utime(spec, (1000, 1000)), os.utime(out / "draft.mp4", (2000, 2000))
    assert client.get("/api/reel?slug=demo")[1]["outdated"] is False
    client.post("/api/reel/patch", {"slug": "demo", "path": "post.caption", "value": "New words"})
    assert client.get("/api/reel?slug=demo")[1]["outdated"] is False  # the same clips: the render still stands
    client.post("/api/reel/clips", {"slug": "demo", "op": "add", "file": "portrait.mp4"})
    assert client.get("/api/reel?slug=demo")[1]["outdated"] is True
