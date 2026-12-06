import json
import os
import stat
import time
from pathlib import Path

import pytest

from reelcut.studio import agents, postiz
from reelcut.studio.schedule import PostizPost, ScheduleEntry, load_schedule, save_schedule
from reelcut.studio.settings import Channel, PostizSettings, Settings, load_settings, save_settings
from reelcut.studio.spec import ReelSpec, save_spec

FIX = Path(__file__).parent / "fixtures/postiz"


class Recorder:
    def __init__(self, *responses):
        self.responses = list(responses)
        self.requests = []

    def __call__(self, req, timeout):
        self.requests.append({"method": req.get_method(), "url": req.full_url, "body": req.data})
        return self.responses.pop(0)


def make_reel(root, slug="demo"):
    folder = root / "reels" / slug
    folder.mkdir(parents=True)
    save_spec(folder, ReelSpec(title="Demo reel", platform="tiktok",
                               post={"caption": "Caption", "hashtags": ["#a"], "first_comment": "Link in bio"}),
              revision=False)
    (folder / "out").mkdir()
    (folder / "out/reel.mp4").write_bytes(b"fake mp4")
    old = time.time() - 60
    os.utime(folder / "spec.json", (old, old))
    return folder


@pytest.fixture
def keyed(studio):
    save_settings(studio, Settings(postiz=PostizSettings(api_key="key-1234", channels={"tiktok": Channel(id="int-tt-1")})))
    return studio


def test_week_view_and_adding(client, studio):
    make_reel(studio)
    status, data = client.post("/api/schedule/add", {"slug": "demo", "platforms": ["tiktok"], "when": "2030-01-02T09:00"})
    assert status == 200 and data["entry"]["status"] == "planned"
    status, week = client.get("/api/schedule?start=2030-01-01")
    assert status == 200 and len(week["days"]) == 7 and week["start"] == "2030-01-01"
    assert week["days"][0]["entries"] == [] and week["days"][1]["date"] == "2030-01-02"
    (shown,) = week["days"][1]["entries"]
    assert (shown["slug"], shown["title"], shown["when"]) == ("demo", "Demo reel", "2030-01-02T09:00")
    assert week["slots_source"] == "settings" and week["slots"] == ["09:00", "12:30", "19:00"]
    assert week["postiz_ready"] is False and week["channels"] == []
    assert week["reels"] == [{"slug": "demo", "title": "Demo reel", "platform": "tiktok", "poster": None, "rendered": True}]
    assert client.get("/api/schedule?start=soon")[0] == 400


def test_add_refusals(client, studio):
    status, data = client.post("/api/schedule/add", {"slug": "nope", "platforms": ["tiktok"]})
    assert status == 400 and "no reel named nope" in data["errors"][0]
    make_reel(studio)
    assert client.post("/api/schedule/add", {"slug": "demo", "platforms": ["myspace"]})[0] == 400
    assert client.post("/api/schedule/add", {"slug": "demo", "platforms": ["tiktok"], "channel": "fax"})[0] == 400


def test_update_and_mark_posted(client, studio):
    make_reel(studio)
    _, data = client.post("/api/schedule/add", {"slug": "demo", "platforms": ["tiktok"], "when": "2030-01-02T09:00"})
    entry_id = data["entry"]["id"]
    status, data = client.post("/api/schedule/update", {"id": entry_id, "note": "film first", "platforms": ["tiktok", "youtube"]})
    assert status == 200 and data["entry"]["note"] == "film first" and data["entry"]["platforms"] == ["tiktok", "youtube"]
    status, data = client.post("/api/schedule/update", {"id": entry_id, "status": "posted"})
    assert data["entry"]["status"] == "posted"
    assert load_schedule(studio)[0].status == "posted"
    status, data = client.post("/api/schedule/update", {"id": entry_id, "slug": "x"})
    assert status == 400 and "can't change" in data["errors"][0]
    assert client.post("/api/schedule/update", {"id": "s_nothere", "note": "x"})[0] == 400


def test_send_through_postiz_in_a_job(client, keyed, monkeypatch):
    make_reel(keyed)
    rec = Recorder((FIX / "upload.json").read_bytes(), b'[{"postId": "p1", "integration": "int-tt-1"}]')
    monkeypatch.setattr(postiz, "urlopen_transport", rec)
    _, data = client.post("/api/schedule/add", {"slug": "demo", "platforms": ["tiktok"], "when": "2030-01-02T09:00"})
    status, data = client.post("/api/schedule/postiz", {"id": data["entry"]["id"]})
    assert status == 200
    job = client.wait_job(data["job"]["id"])
    assert job["status"] == "done", job
    (entry,) = load_schedule(keyed)
    assert entry.status == "queued" and entry.postiz[0].id == "p1"
    body = json.loads(rec.requests[1]["body"])
    assert body["posts"][0]["value"][1] == {"content": "Link in bio", "image": []}
    status, data = client.post("/api/schedule/postiz", {"id": entry.id})
    assert status == 400 and "already sent" in data["errors"][0]


def test_a_failed_send_is_saved(client, studio):
    make_reel(studio)
    _, data = client.post("/api/schedule/add", {"slug": "demo", "platforms": ["tiktok"], "when": "2030-01-02T09:00"})
    _, data = client.post("/api/schedule/postiz", {"id": data["entry"]["id"]})
    job = client.wait_job(data["job"]["id"])
    assert job["status"] == "failed" and "No Postiz API key" in job["message"]
    (entry,) = load_schedule(studio)
    assert entry.status == "failed" and "No Postiz API key" in entry.error


def test_delete_cancels_a_queued_post(client, keyed, monkeypatch):
    save_schedule(keyed, [ScheduleEntry(id="s_00000001", slug="demo", platforms=["tiktok"], when="2030-01-02T09:00",
                                        status="queued", postiz=[PostizPost(id="p1")])])
    rec = Recorder(b"")
    monkeypatch.setattr(postiz, "urlopen_transport", rec)
    assert client.post("/api/schedule/delete", {"id": "s_00000001"})[0] == 200
    assert rec.requests[0]["method"] == "DELETE" and load_schedule(keyed) == []


def test_manual_posting_opens_the_folder(client, studio, monkeypatch):
    make_reel(studio)
    opened = []
    monkeypatch.setattr(agents, "open_path", opened.append)
    _, data = client.post("/api/schedule/add", {"slug": "demo", "platforms": ["tiktok"], "channel": "manual"})
    status, data = client.post("/api/schedule/manual", {"id": data["entry"]["id"]})
    assert status == 200 and data["caption"] == "Caption\n\n#a" and data["first_comment"] == "Link in bio"
    assert opened == [studio / "reels/demo/out"]


def test_settings_never_send_the_key_back(client, studio):
    status, data = client.post("/api/settings", {"postiz": {"api_key": "secret-9876"}, "slots": ["19:00", "08:00"]})
    assert status == 200 and data["postiz"]["key_hint"] == "••••9876" and data["slots"] == ["08:00", "19:00"]
    assert "secret" not in json.dumps(data) and "secret" not in json.dumps(client.get("/api/settings")[1])
    assert stat.S_IMODE((studio / "settings.json").stat().st_mode) == 0o600
    client.post("/api/settings", {"postiz": {"api_key": "", "tiktok_method": "DIRECT_POST"}})  # blank keeps the key
    s = load_settings(studio)
    assert (s.postiz.api_key, s.postiz.tiktok_method) == ("secret-9876", "DIRECT_POST")
    client.post("/api/settings", {"postiz": {"clear_key": True}})
    assert load_settings(studio).postiz.api_key == ""
    status, data = client.post("/api/settings", {"slots": ["25:00"]})
    assert status == 400 and "HH:MM" in data["errors"][0]
    assert client.post("/api/settings", {"postiz": {"base_url": "http://evil.example"}})[0] == 400


def test_channels_come_from_postiz(client, keyed, monkeypatch):
    monkeypatch.setattr(postiz, "urlopen_transport", Recorder((FIX / "integrations.json").read_bytes()))
    status, data = client.post("/api/postiz/channels", {})
    assert status == 200
    assert [(c["id"], c["platform"]) for c in data["channels"]] == [
        ("int-tt-1", "tiktok"), ("int-ig-1", "instagram"), ("int-yt-1", "youtube"), ("int-fb-1", "facebook")]


def test_channels_without_a_key(client):
    status, data = client.post("/api/postiz/channels", {})
    assert status == 400 and "No Postiz API key" in data["errors"][0]


def test_delete_partial_cancel_keeps_the_entry_with_what_is_left(client, keyed, monkeypatch):
    import io
    import urllib.error
    save_schedule(keyed, [ScheduleEntry(id="s_00000001", slug="demo", platforms=["tiktok", "youtube"],
                                        when="2030-01-02T09:00", status="queued",
                                        postiz=[PostizPost(id="p1"), PostizPost(id="p2")])])
    boom = urllib.error.HTTPError("https://x", 500, "no", {}, io.BytesIO(b"down"))
    monkeypatch.setattr(postiz, "urlopen_transport", Recorder(b"", boom))
    assert client.post("/api/schedule/delete", {"id": "s_00000001"})[0] >= 400
    (left,) = load_schedule(keyed)
    assert [p.id for p in left.postiz] == ["p2"]


def test_send_for_a_deleted_entry_adds_it_back(client, keyed, monkeypatch):
    make_reel(keyed)
    _, data = client.post("/api/schedule/add", {"slug": "demo", "platforms": ["tiktok"], "when": "2030-01-02T09:00"})
    entry_id = data["entry"]["id"]

    def accept_after_delete(req, timeout):
        if req.full_url.endswith("/posts"):
            save_schedule(keyed, [])
            return b'[{"postId": "p1", "integration": "int-tt-1"}]'
        return (FIX / "upload.json").read_bytes()
    monkeypatch.setattr(postiz, "urlopen_transport", accept_after_delete)
    _, data = client.post("/api/schedule/postiz", {"id": entry_id})
    assert client.wait_job(data["job"]["id"])["status"] == "done"
    (entry,) = load_schedule(keyed)
    assert entry.status == "queued" and entry.postiz[0].id == "p1"
