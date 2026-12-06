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
    assert clips[0] == ("landscape.mp4", 0.0, 4.0)  # the 4 s fixture is shorter than the 5 s cap
    assert len(clips) == 4 and len(revisions(ws / "reels/demo")) == 2


def test_clips_add_caps_long_videos_at_five_seconds(ws, client, monkeypatch):
    from reelcut.media import MediaInfo

    info = MediaInfo(path="x", duration=42.0, width=720, height=1280, has_video=True, has_audio=True, still=False,
                     video_codec="h264", audio_codec="aac", sample_rate=48000, channels=2)
    monkeypatch.setattr(api_reels, "cached_probe", lambda path: info)
    assert client.post("/api/reel/clips", {"slug": "demo", "op": "add", "file": "portrait.mp4"})[0] == 200
    assert _clips(ws)[-1] == ("portrait.mp4", 0.0, 5.0)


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
