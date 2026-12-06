import datetime as dt
import io
import json
import os
import time
import urllib.error
from pathlib import Path

import pytest
from pydantic import ValidationError

from reelcut.cli import main
from reelcut.studio import api_reels, postiz, schedule
from reelcut.studio.schedule import PostizPost, ScheduleEntry, load_schedule, save_schedule
from reelcut.studio.settings import Channel, PostizSettings, Settings, load_settings, save_settings
from reelcut.studio.spec import ReelSpec, save_spec

FIX = Path(__file__).parent / "fixtures/postiz"
NOW = dt.datetime(2026, 12, 6, 12, 0)


def clock():
    return NOW


class Recorder:
    """A fake Postiz transport: recorded bodies in order, every request remembered."""

    def __init__(self, *responses):
        self.responses = list(responses)
        self.requests = []

    def __call__(self, req, timeout):
        self.requests.append({"method": req.get_method(), "url": req.full_url, "body": req.data})
        r = self.responses.pop(0)
        if isinstance(r, Exception):
            raise r
        return r


def recorded(name):
    return (FIX / name).read_bytes()


def make_reel(root, slug="demo", rendered=True):
    folder = root / "reels" / slug
    folder.mkdir(parents=True)
    save_spec(folder, ReelSpec(title="Demo reel", platform="tiktok",
                               texts=[{"text": "Hook line", "at": 0.0, "duration": 2.0}],
                               post={"caption": "Caption", "hashtags": ["#a"]}), revision=False)
    if rendered:
        (folder / "out").mkdir()
        (folder / "out/reel.mp4").write_bytes(b"fake mp4")
        old = time.time() - 60
        os.utime(folder / "spec.json", (old, old))  # the render is newer than the spec
    return folder


@pytest.fixture
def keyed(studio):
    save_settings(studio, Settings(postiz=PostizSettings(
        api_key="key-1234", channels={"tiktok": Channel(id="int-tt-1"), "youtube": Channel(id="int-yt-1")})))
    return studio


def client_for(root, rec):
    return postiz.Client(load_settings(root).postiz, rec)


def test_entry_normalizes_and_validates():
    e = ScheduleEntry(slug="demo", platforms=["tiktok", "tiktok", "youtube"], when="2030-01-02T09:00:30")
    assert (e.when, e.platforms, e.status, e.channel) == ("2030-01-02T09:00", ["tiktok", "youtube"], "planned", "postiz")
    assert e.id.startswith("s_") and len(e.id) == 10
    for bad in ({"platforms": []}, {"when": "tomorrow"}, {"slug": "Bad Name"}, {"platforms": ["myspace"]}):
        with pytest.raises(ValidationError):
            ScheduleEntry(**{"slug": "demo", "platforms": ["tiktok"], "when": "2030-01-02T09:00", **bad})


def test_save_and_load_sorted(studio):
    late = ScheduleEntry(slug="b", platforms=["tiktok"], when="2030-01-03T09:00")
    early = ScheduleEntry(slug="a", platforms=["youtube"], when="2030-01-01T09:00")
    save_schedule(studio, [late, early])
    data = json.loads((studio / "schedule.json").read_text())
    assert data["version"] == 1 and [e["slug"] for e in data["entries"]] == ["a", "b"]
    assert load_schedule(studio) == [early, late]


def test_missing_and_broken_schedule_file(studio):
    assert load_schedule(studio) == []
    (studio / "schedule.json").write_text("{")
    with pytest.raises(ValueError, match="schedule.json is broken"):
        load_schedule(studio)


def test_next_free_slot():
    slots = ["09:00", "12:30", "19:00"]
    taken = [ScheduleEntry(slug="a", platforms=["tiktok"], when="2026-12-06T12:30")]
    assert schedule.next_free_slot(taken, slots, NOW) == "2026-12-06T19:00"
    taken.append(ScheduleEntry(slug="b", platforms=["tiktok"], when="2026-12-06T19:00"))
    assert schedule.next_free_slot(taken, slots, NOW) == "2026-12-07T09:00"


def test_add_saves_and_needs_a_reel(studio):
    make_reel(studio)
    e = schedule.add(studio, "demo", [], "2030-01-02T09:00", clock=clock)
    assert e.platforms == ["tiktok"]  # the reel's own platform
    assert e.events == [{"at": "2026-12-06T12:00", "text": "Planned"}]
    assert load_schedule(studio) == [e]
    with pytest.raises(ValueError, match="no reel named nope"):
        schedule.add(studio, "nope", ["tiktok"], "2030-01-02T09:00")


def test_send_to_postiz_queues_the_post(keyed):
    make_reel(keyed)
    entry = schedule.add(keyed, "demo", ["tiktok", "youtube"], "2030-01-02T09:00", clock=clock)
    rec = Recorder(recorded("upload.json"), recorded("posts.json"))
    sent = schedule.send_to_postiz(keyed, entry, client=client_for(keyed, rec), clock=clock)
    assert sent.status == "queued" and sent.error == ""
    assert sent.postiz == [PostizPost(id="post-tt-1", integration="int-tt-1", platform="tiktok"),
                           PostizPost(id="post-yt-1", integration="int-yt-1", platform="youtube")]
    assert sent.events[-1]["text"] == "Queued in Postiz for tiktok, youtube"
    payload = json.loads(rec.requests[1]["body"])
    assert payload["posts"][0]["value"] == [{"content": "Caption\n\n#a", "image": [
        {"id": "up-123", "path": "https://uploads.postiz.com/2026/12/06/reel.mp4"}]}]
    assert payload["posts"][1]["settings"]["title"] == "Demo reel"
    assert entry.status == "planned"  # the caller's entry is untouched; it saves the copy


def test_send_now_marks_posted(keyed):
    make_reel(keyed)
    entry = schedule.add(keyed, "demo", ["tiktok"], "2030-01-02T09:00", clock=clock)
    rec = Recorder(recorded("upload.json"), b'[{"postId": "p1", "integration": "int-tt-1"}]')
    sent = schedule.send_to_postiz(keyed, entry, now=True, client=client_for(keyed, rec), clock=clock)
    assert (sent.status, sent.when) == ("posted", "2026-12-06T12:00")
    assert json.loads(rec.requests[1]["body"])["type"] == "now"


def test_stale_render_is_refused(keyed):
    folder = make_reel(keyed)
    later = time.time() + 60
    os.utime(folder / "spec.json", (later, later))  # edited after the render
    entry = schedule.add(keyed, "demo", ["tiktok"], "2030-01-02T09:00")
    rec = Recorder()
    sent = schedule.send_to_postiz(keyed, entry, client=client_for(keyed, rec), clock=clock)
    assert sent.status == "failed" and "render again" in sent.error and rec.requests == []


def test_postiz_errors_mark_the_entry_failed(keyed):
    make_reel(keyed)
    entry = schedule.add(keyed, "demo", ["tiktok"], "2030-01-02T09:00")
    error = urllib.error.HTTPError("https://x", 401, "no", {}, io.BytesIO(b"bad key"))
    sent = schedule.send_to_postiz(keyed, entry, client=client_for(keyed, Recorder(error)), clock=clock)
    assert sent.status == "failed" and "401" in sent.error
    assert sent.events[-1]["text"].startswith("Postiz: Postiz 401")


def test_no_key_fails_without_a_request(studio):
    make_reel(studio)
    entry = schedule.add(studio, "demo", ["tiktok"], "2030-01-02T09:00")
    sent = schedule.send_to_postiz(studio, entry, client=client_for(studio, Recorder()), clock=clock)
    assert sent.status == "failed" and "No Postiz API key" in sent.error


def test_sending_twice_is_refused(keyed):
    make_reel(keyed)
    queued = ScheduleEntry(slug="demo", platforms=["tiktok"], when="2030-01-02T09:00", status="queued",
                           postiz=[PostizPost(id="p1")])
    with pytest.raises(ValueError, match="already queued"):
        schedule.send_to_postiz(keyed, queued, client=client_for(keyed, Recorder()))


def test_cancel_in_postiz(keyed):
    queued = ScheduleEntry(slug="demo", platforms=["tiktok", "youtube"], when="2030-01-02T09:00", status="queued",
                           postiz=[PostizPost(id="p1"), PostizPost(id="p2")])
    rec = Recorder(b"", b"")
    out = schedule.cancel_in_postiz(keyed, queued, client=client_for(keyed, rec), clock=clock)
    assert (out.status, out.postiz) == ("planned", [])
    assert [(r["method"], r["url"].rsplit("/", 1)[1]) for r in rec.requests] == [("DELETE", "p1"), ("DELETE", "p2")]


def test_apply_update_rules():
    e = ScheduleEntry(slug="demo", platforms=["tiktok"], when="2030-01-02T09:00")
    moved = schedule.apply_update(e, {"when": "2030-01-03T19:00", "note": "later"}, clock=clock)
    assert (moved.when, moved.note, moved.events[-1]["text"]) == ("2030-01-03T19:00", "later", "Changed")
    posted = schedule.apply_update(e, {"status": "posted"}, clock=clock)
    assert (posted.status, posted.when, posted.events[-1]["text"]) == ("posted", "2026-12-06T12:00", "Marked as posted")
    with pytest.raises(ValueError, match="can't change"):
        schedule.apply_update(e, {"slug": "other"})
    with pytest.raises(ValueError, match="planned or posted"):
        schedule.apply_update(e, {"status": "queued"})
    queued = ScheduleEntry(slug="demo", platforms=["tiktok"], when="2030-01-02T09:00", status="queued",
                           postiz=[PostizPost(id="p1")])
    with pytest.raises(ValueError, match="cancel it there first"):
        schedule.apply_update(queued, {"when": "2030-01-05T09:00"})
    assert schedule.apply_update(queued, {"note": "ok"}).note == "ok"


def test_reel_status_follows_the_schedule(studio):
    make_reel(studio)
    assert api_reels.reel_status(studio, "demo", [], True) == "rendered"
    entry = schedule.add(studio, "demo", ["tiktok"], "2030-01-02T09:00")
    assert api_reels.reel_status(studio, "demo", [], True) == "scheduled"
    save_schedule(studio, [schedule.apply_update(entry, {"status": "posted"})])
    assert api_reels.reel_status(studio, "demo", [], True) == "posted"
    (studio / "schedule.json").write_text("{")  # a broken schedule doesn't break the reel list
    assert api_reels.reel_status(studio, "demo", [], False) == "linted"


def test_schedule_commands(studio, capsys):
    make_reel(studio)
    assert main(["schedule", "add", "demo", "2030-01-02T09:00", "--platform", "tiktok", "--platform", "youtube"]) == 0
    assert main(["schedule", "add", "demo", "--manual", "--note", "by hand"]) == 0  # next free posting time
    entries = load_schedule(studio)
    assert [e.platforms for e in entries][0] in (["tiktok"], ["tiktok", "youtube"])
    assert {e.channel for e in entries} == {"postiz", "manual"}
    capsys.readouterr()
    assert main(["schedule", "list"]) == 0
    out = capsys.readouterr().out
    assert "2030-01-02T09:00" in out and "(manual)" in out
    assert main(["schedule", "remove", entries[0].id]) == 0
    assert len(load_schedule(studio)) == 1
    assert main(["schedule", "remove", "s_nothere"]) == 1
    assert main(["schedule"]) == 1  # a subcommand is required


def test_schedule_remove_cancels_a_queued_post(keyed, monkeypatch):
    save_schedule(keyed, [ScheduleEntry(id="s_00000001", slug="demo", platforms=["tiktok"], when="2030-01-02T09:00",
                                        status="queued", postiz=[PostizPost(id="p1")])])
    rec = Recorder(b"")
    monkeypatch.setattr(postiz, "urlopen_transport", rec)
    assert main(["schedule", "remove", "s_00000001"]) == 0
    assert rec.requests[0]["method"] == "DELETE" and load_schedule(keyed) == []


def test_post_command(keyed, monkeypatch, capsys):
    make_reel(keyed)
    rec = Recorder(recorded("upload.json"), b'[{"postId": "p1", "integration": "int-tt-1"}]')
    monkeypatch.setattr(postiz, "urlopen_transport", rec)
    assert main(["post", "demo"]) == 0
    assert "Posted demo on tiktok" in capsys.readouterr().out
    assert [e.status for e in load_schedule(keyed)] == ["posted"]
    assert main(["post", "demo", "--when", "2020-01-01T09:00"]) == 1
    assert "in the past" in capsys.readouterr().err
    assert sorted(e.status for e in load_schedule(keyed)) == ["failed", "posted"]  # the failure is kept, with its reason


def test_update_schedule_reloads_and_serializes(studio):
    make_reel(studio)
    a = schedule.add(studio, "demo", ["tiktok"], "2030-01-02T09:00")
    # a writer that slipped in between a caller's read and write is kept
    stale = load_schedule(studio)
    b = ScheduleEntry(slug="demo", platforms=["tiktok"], when="2030-01-03T09:00")
    schedule.upsert(studio, b)
    schedule.update_schedule(studio, lambda entries: [e for e in entries if e.id != a.id])
    assert [e.id for e in load_schedule(studio)] == [b.id] and len(stale) == 1


def test_lock_times_out(studio, monkeypatch):
    import fcntl
    monkeypatch.setattr(schedule, "LOCK_TIMEOUT_S", 0.1)
    with (studio / "schedule.lock").open("a") as f:
        fcntl.flock(f, fcntl.LOCK_EX)
        with pytest.raises(ValueError, match="busy"):
            schedule.update_schedule(studio, lambda e: e)


def test_remove_keeps_concurrent_edits(keyed, monkeypatch):
    queued = ScheduleEntry(id="s_00000001", slug="demo", platforms=["tiktok"], when="2030-01-02T09:00",
                           status="queued", postiz=[PostizPost(id="p1")])
    other = ScheduleEntry(id="s_00000002", slug="demo", platforms=["tiktok"], when="2030-01-03T09:00")
    save_schedule(keyed, [queued])

    def delete_then_someone_adds(req, timeout):
        schedule.upsert(keyed, other)  # written while the DELETE is in flight
        return b""
    monkeypatch.setattr(postiz, "urlopen_transport", delete_then_someone_adds)
    assert main(["schedule", "remove", "s_00000001"]) == 0
    assert [e.id for e in load_schedule(keyed)] == ["s_00000002"]


def test_partial_cancel_keeps_only_what_is_still_queued(keyed, monkeypatch):
    queued = ScheduleEntry(id="s_00000001", slug="demo", platforms=["tiktok", "youtube"], when="2030-01-02T09:00",
                           status="queued", postiz=[PostizPost(id="p1"), PostizPost(id="p2")])
    save_schedule(keyed, [queued])
    boom = urllib.error.HTTPError("https://x", 500, "no", {}, io.BytesIO(b"down"))
    monkeypatch.setattr(postiz, "urlopen_transport", Recorder(b"", boom))
    assert main(["schedule", "remove", "s_00000001"]) == 1
    (left,) = load_schedule(keyed)
    assert [p.id for p in left.postiz] == ["p2"]
    rec = Recorder(urllib.error.HTTPError("https://x", 404, "gone", {}, io.BytesIO(b"")))
    monkeypatch.setattr(postiz, "urlopen_transport", rec)
    assert main(["schedule", "remove", "s_00000001"]) == 0  # 404 counts as cancelled
    assert load_schedule(keyed) == []


def test_post_records_ids_even_if_the_entry_vanished(keyed, monkeypatch):
    make_reel(keyed)

    def vanish_then_accept(req, timeout):
        if req.get_method() == "POST" and req.full_url.endswith("/posts"):
            save_schedule(keyed, [])  # removed while the post was in flight
            return b'[{"postId": "p1", "integration": "int-tt-1", "extra": 1}]'
        return recorded("upload.json")
    monkeypatch.setattr(postiz, "urlopen_transport", vanish_then_accept)
    assert main(["post", "demo"]) == 0
    (e,) = load_schedule(keyed)
    assert (e.status, [p.id for p in e.postiz]) == ("posted", ["p1"])


def test_post_unexpected_error_marks_failed_not_planned(keyed, monkeypatch, capsys):
    make_reel(keyed)
    def explode(*a, **k):
        raise OSError("disk gone")
    monkeypatch.setattr(schedule, "send_to_postiz", explode)
    assert main(["post", "demo"]) == 1
    (e,) = load_schedule(keyed)
    assert e.status == "failed" and "disk gone" in e.error
