import datetime as dt
import io
import json
import urllib.error

import pytest

from reelcut.studio import api_schedule, direct, schedule
from reelcut.studio.schedule import load_schedule, save_schedule
from reelcut.studio.settings import DirectSettings, InstagramAccount, Settings, load_settings, save_settings
from test_studio_schedule import NOW, Recorder, clock, make_reel

TOKEN = "IGQsecret-token-9876"
ACCOUNT = InstagramAccount(token=TOKEN, user_id="17841400000000001", username="demo.acct", issued="2026-12-05T00:00:00+00:00")
SCHED = DirectSettings(instagram=ACCOUNT, scheduler_url="https://sched.example.cloud", scheduler_key="sch-key-4321")
PUBLISH = (b'{"id": "c1", "uri": "https://rupload.facebook.com/ig-api-upload/c1"}', b'{"success": true}',
           b'{"status_code": "IN_PROGRESS"}', b'{"status_code": "FINISHED"}', b'{"id": "m1"}',
           b'{"permalink": "https://www.instagram.com/reel/abc/"}')


def http_error(code, body):
    return urllib.error.HTTPError("https://x", code, "bad", {}, io.BytesIO(body))


def ok(value):
    return json.dumps({"status": "success", "value": value}).encode()


@pytest.fixture
def connected(studio):
    save_settings(studio, Settings(direct=SCHED))
    return studio


def entry_for(root, when="2030-01-02T09:00", platforms=("instagram",)):
    make_reel(root)
    return schedule.add(root, "demo", list(platforms), when, clock=clock)


def test_publish_uploads_waits_and_returns_the_link(tmp_path):
    video = tmp_path / "v.mp4"
    video.write_bytes(b"12345")
    rec, naps, said = Recorder(*PUBLISH), [], []
    link = direct.Instagram(ACCOUNT, rec, naps.append).publish(video, "Cap & tion #a", said.append)
    assert link == "https://www.instagram.com/reel/abc/"
    start, upload, poll, _, publish, _ = rec.requests
    assert start["url"] == "https://graph.instagram.com/17841400000000001/media"
    assert b"media_type=REELS" in start["body"] and b"caption=Cap%20%26%20tion%20%23a" in start["body"]
    assert upload["url"].startswith("https://rupload.facebook.com/") and upload["body"] == b"12345"
    assert "fields=status_code" in poll["url"]
    assert publish["url"].endswith("/media_publish") and b"creation_id=c1" in publish["body"]
    assert naps == [direct.POLL_S] and said[0] == "Starting the reel on Instagram" and said[-1] == "Publishing"


def test_facebook_graph_tokens_use_the_facebook_host():
    assert direct.api_base("EAAabc") == "https://graph.facebook.com/v26.0"
    assert direct.api_base("IGQabc") == "https://graph.instagram.com"


def test_publish_reports_instagrams_own_words(tmp_path):
    video = tmp_path / "v.mp4"
    video.write_bytes(b"1")
    ig = direct.Instagram(ACCOUNT, Recorder(http_error(400, b'{"error": {"message": "Session has expired"}}')))
    with pytest.raises(direct.DirectError, match="Session has expired"):
        ig.publish(video, "c")
    ig = direct.Instagram(ACCOUNT, Recorder(PUBLISH[0], http_error(400, b'{"debug_info": {"message": "bad file"}}')))
    with pytest.raises(direct.DirectError, match="The upload didn't go through: bad file"):
        ig.publish(video, "c")
    ig = direct.Instagram(ACCOUNT, Recorder(PUBLISH[0], PUBLISH[1], b'{"status_code": "ERROR", "status": "too long"}'))
    with pytest.raises(direct.DirectError, match="couldn't use the video: too long"):
        ig.publish(video, "c")
    with pytest.raises(direct.DirectError, match="Connect your Instagram account first"):
        direct.Instagram(InstagramAccount()).publish(video, "c")


def test_a_posted_reel_without_a_link_still_counts(tmp_path):
    video = tmp_path / "v.mp4"
    video.write_bytes(b"1")
    rec = Recorder(*PUBLISH[:5], http_error(500, b"oops"))
    assert direct.Instagram(ACCOUNT, rec, lambda s: None).publish(video, "c") == ""


def test_connect_reads_the_account_behind_a_token():
    rec = Recorder(b'{"user_id": 17841400000000001, "username": "demo.acct"}')
    a = direct.connect(f"  {TOKEN} ", rec, NOW.replace(tzinfo=dt.UTC))
    assert (a.token, a.user_id, a.username, a.issued) == (TOKEN, "17841400000000001", "demo.acct", "2026-12-06T12:00:00+00:00")
    fb = direct.connect("EAAtoken", Recorder(b'{"data": [{"id": "178", "username": "biz"}]}'))
    assert (fb.user_id, fb.username) == ("178", "biz")


def test_connect_refusals():
    with pytest.raises(direct.DirectError, match="Paste an Instagram access token"):
        direct.connect("  ")
    with pytest.raises(direct.DirectError, match="didn't accept that token: Invalid OAuth"):
        direct.connect(TOKEN, Recorder(http_error(400, b'{"error": {"message": "Invalid OAuth access token"}}')))
    with pytest.raises(direct.DirectError, match="more than one Instagram account"):
        direct.connect("EAAx", Recorder(b'{"data": [{"id": "1", "username": "a"}, {"id": "2", "username": "b"}]}'))
    with pytest.raises(direct.DirectError, match="no Instagram account assigned"):
        direct.connect("EAAx", Recorder(b'{"data": []}'))
    with pytest.raises(direct.DirectError, match="didn't say which account"):
        direct.connect(TOKEN, Recorder(b'{"username": ""}'))


def test_old_tokens_are_renewed_and_new_ones_left_alone():
    now = dt.datetime(2026, 12, 20, tzinfo=dt.UTC)
    rec = Recorder(b'{"access_token": "IGQnew"}')
    new = direct.refreshed(ACCOUNT, rec, now)
    assert (new.token, new.issued, new.username) == ("IGQnew", "2026-12-20T00:00:00+00:00", "demo.acct")
    assert "grant_type=ig_refresh_token" in rec.requests[0]["url"]
    assert direct.refreshed(ACCOUNT, Recorder(), dt.datetime(2026, 12, 8, tzinfo=dt.UTC)) is None  # two days old
    assert direct.refreshed(ACCOUNT.model_copy(update={"token": "EAAx"}), Recorder(), now) is None
    assert direct.refreshed(ACCOUNT, Recorder(http_error(400, b"{}")), now) is None  # keeps posting on the old one


def test_scheduler_uploads_then_schedules(tmp_path):
    video = tmp_path / "v.mp4"
    video.write_bytes(b"12345")
    rec = Recorder(ok("https://sched.example.cloud/api/storage/upload?token=u"), b'{"storageId": "st1"}',
                   ok({"id": "p1", "status": "scheduled"}))
    when = dt.datetime(2030, 1, 2, 9, 0)
    post = direct.Scheduler(SCHED, rec).schedule(video, "Title", "Cap", when, ACCOUNT)
    assert post["id"] == "p1"
    first, upload, last = rec.requests
    assert first["url"] == "https://sched.example.cloud/api/mutation"
    assert json.loads(first["body"]) == {"path": "posts:uploadUrl", "args": {"secret": "sch-key-4321"}, "format": "json"}
    assert upload["body"] == b"12345"
    args = json.loads(last["body"])["args"]
    assert args == {"storageId": "st1", "title": "Title", "caption": "Cap", "publishAt": when.astimezone().timestamp() * 1000,
                    "igUserId": "17841400000000001", "username": "demo.acct", "token": TOKEN,
                    "apiBase": "https://graph.instagram.com", "secret": "sch-key-4321"}


def test_scheduler_errors_and_setup():
    with pytest.raises(direct.DirectError, match="scheduler isn't set up"):
        direct.Scheduler(DirectSettings()).posts()
    with pytest.raises(direct.DirectError, match="wrong secret"):
        direct.Scheduler(SCHED, Recorder(b'{"status": "error", "errorMessage": "wrong secret"}')).posts()
    rec = Recorder(ok([{"id": "p1"}, "junk"]), ok({"id": "p1", "status": "cancelled"}), ok(None))
    s = direct.Scheduler(SCHED, rec)
    assert s.posts() == [{"id": "p1"}]
    s.remove("p1")
    assert rec.requests[0]["url"].endswith("/api/query")
    assert [json.loads(r["body"])["path"] for r in rec.requests[1:]] == ["posts:cancel", "posts:remove"]
    assert json.loads(rec.requests[2]["body"])["args"] == {"id": "p1", "secret": "sch-key-4321"}
    already = b'{"status": "error", "errorMessage": "x", "errorData": "It\'s already published."}'
    direct.Scheduler(SCHED, Recorder(already, ok(None))).remove("p1")  # nothing left to cancel: just forget it
    with pytest.raises(direct.DirectError, match="wrong secret"):
        direct.Scheduler(SCHED, Recorder(b'{"status": "error", "errorMessage": "wrong secret"}')).remove("p1")


def test_old_reelcut_accounts_are_read(tmp_path):
    assert direct.old_reelcut(tmp_path) == {"account": None, "scheduler_url": "", "scheduler_key": ""}
    (tmp_path / "instagram.json").write_text(json.dumps({"token": "t", "userId": "9", "username": "old", "issued": "2026-11-01"}))
    (tmp_path / "scheduler.json").write_text(json.dumps({"url": "https://s.example.cloud/", "key": " k "}))
    old = direct.old_reelcut(tmp_path)
    assert old["account"] == InstagramAccount(token="t", user_id="9", username="old", issued="2026-11-01")
    assert (old["scheduler_url"], old["scheduler_key"]) == ("https://s.example.cloud", "k")


def test_send_direct_now_posts_and_keeps_the_link(connected):
    entry = entry_for(connected)
    ig = direct.Instagram(ACCOUNT, Recorder(*PUBLISH), lambda s: None)
    sent = schedule.send_direct(connected, entry, now=True, instagram=ig, clock=clock)
    assert (sent.status, sent.channel, sent.when, sent.link) == ("posted", "direct", "2026-12-06T12:00",
                                                                 "https://www.instagram.com/reel/abc/")
    assert sent.events[-1]["text"] == "Posted to Instagram as @demo.acct"
    assert b"caption=Caption%0A%0A%23a" in ig.transport.requests[0]["body"]
    assert entry.status == "planned"
    with pytest.raises(ValueError, match="already posted"):
        schedule.send_direct(connected, sent, now=True, instagram=ig, clock=clock)


def test_send_direct_later_goes_to_the_scheduler(connected):
    entry = entry_for(connected, when="2026-12-07T09:00")
    rec = Recorder(ok("https://sched.example.cloud/up"), b'{"storageId": "st1"}', ok({"id": "p1"}))
    sent = schedule.send_direct(connected, entry, scheduler=direct.Scheduler(SCHED, rec), clock=clock)
    assert (sent.status, sent.channel, sent.direct_id, sent.error) == ("queued", "direct", "p1", "")
    assert "it posts even if Reel Studio is closed" in sent.events[-1]["text"]
    assert json.loads(rec.requests[2]["body"])["args"]["title"] == "Demo reel"
    with pytest.raises(ValueError, match="already queued"):
        schedule.send_direct(connected, sent, scheduler=direct.Scheduler(SCHED, Recorder()), clock=clock)


def test_send_direct_refusals_fail_the_entry_without_calling_out(connected):
    none = direct.Scheduler(SCHED, Recorder())
    entry = entry_for(connected, platforms=("instagram", "tiktok"))
    assert "Instagram only: take tiktok off" in schedule.send_direct(connected, entry, scheduler=none, clock=clock).error
    for when, reason in (("2026-12-06T11:00", "That time has passed"), ("2027-06-01T09:00", "up to 75 days ahead")):
        e = schedule.add(connected, "demo", ["instagram"], when, clock=clock)
        out = schedule.send_direct(connected, e, scheduler=none, clock=clock)
        assert out.status == "failed" and reason in out.error
    (connected / "reels/demo/out/reel.mp4").unlink()
    e = schedule.add(connected, "demo", ["instagram"], "2026-12-07T09:00", clock=clock)
    assert schedule.send_direct(connected, e, scheduler=none, clock=clock).error == "Render the reel first"
    assert none.transport.requests == []


def test_a_retry_clears_the_earlier_failed_scheduler_post(connected):
    entry = entry_for(connected, when="2026-12-07T09:00").model_copy(update={"status": "failed", "direct_id": "old1"})
    rec = Recorder(ok(None), ok(None), ok("https://sched.example.cloud/up"), b'{"storageId": "st1"}', ok({"id": "p2"}))
    sent = schedule.send_direct(connected, entry, scheduler=direct.Scheduler(SCHED, rec), clock=clock)
    assert json.loads(rec.requests[1]["body"])["path"] == "posts:remove"
    assert (sent.status, sent.direct_id) == ("queued", "p2")


def queued(root, direct_id="p1", **more):
    entry = entry_for(root, when="2026-12-07T09:00").model_copy(
        update={"status": "queued", "channel": "direct", "direct_id": direct_id, **more})
    save_schedule(root, [entry])
    return entry


@pytest.mark.parametrize("post, status, link, direct_id", [
    ({"id": "p1", "status": "published", "permalink": "https://www.instagram.com/reel/x/"}, "posted",
     "https://www.instagram.com/reel/x/", ""),
    ({"id": "p1", "status": "failed", "error": "token expired"}, "failed", "", "p1"),
    ({"id": "p1", "status": "cancelled"}, "planned", "", ""),
    ({"id": "other", "status": "scheduled"}, "planned", "", ""),
])
def test_sync_records_what_the_scheduler_did(connected, post, status, link, direct_id):
    queued(connected)
    assert schedule.sync_direct(connected, scheduler=direct.Scheduler(SCHED, Recorder(ok([post]))), clock=clock)
    e = load_schedule(connected)[0]
    assert (e.status, e.link, e.direct_id) == (status, link, direct_id)
    if status == "failed":
        assert e.error == "token expired"


def test_sync_leaves_waiting_posts_and_skips_the_call_when_nothing_waits(connected):
    assert schedule.sync_direct(connected, scheduler=direct.Scheduler(SCHED, Recorder())) is False  # no request made
    queued(connected)
    rec = Recorder(ok([{"id": "p1", "status": "scheduled"}]))
    assert schedule.sync_direct(connected, scheduler=direct.Scheduler(SCHED, rec)) is False
    assert load_schedule(connected)[0].status == "queued"


def test_a_scheduler_post_cant_be_moved_and_removing_cancels_it(connected):
    entry = queued(connected)
    with pytest.raises(ValueError):
        schedule.apply_update(entry, {"when": "2026-12-08T09:00"})
    rec = Recorder(ok(None), ok(None))
    schedule.cancel_and_remove(connected, entry.id, scheduler=direct.Scheduler(SCHED, rec))
    assert json.loads(rec.requests[1]["body"])["args"]["id"] == "p1" and load_schedule(connected) == []


def test_a_failed_cancel_keeps_the_entry(connected):
    entry = queued(connected)
    bad = direct.Scheduler(SCHED, Recorder(http_error(500, b'{"errorMessage": "down"}')))
    with pytest.raises(direct.DirectError, match="down"):
        schedule.cancel_and_remove(connected, entry.id, scheduler=bad)
    assert len(load_schedule(connected)) == 1


def old_config(tmp_path):
    folder = tmp_path / "old-reelcut"
    folder.mkdir()
    (folder / "instagram.json").write_text(json.dumps({"token": "old-token-1111", "userId": "9", "username": "old.acct"}))
    (folder / "scheduler.json").write_text(json.dumps({"url": "https://old.example.cloud", "key": "old-key-2222"}))


def test_settings_show_who_is_connected_but_no_secrets(client, connected, tmp_path):
    old_config(tmp_path)
    status, data = client.get("/api/settings")
    assert status == 200
    assert data["direct"] == {"username": "demo.acct", "token_hint": "••••9876", "scheduler_url": "https://sched.example.cloud",
                              "scheduler_key_hint": "••••4321", "reelcut": {"username": "old.acct", "scheduler": True}}
    raw = json.dumps(data)
    assert TOKEN not in raw and "sch-key-4321" not in raw and "old-token-1111" not in raw and "old-key-2222" not in raw
    _, sched = client.get("/api/schedule")
    assert sched["direct"] == {"username": "demo.acct", "scheduler": True, "platforms": ["instagram"]}
    assert TOKEN not in json.dumps(sched)


def test_import_takes_the_old_reelcut_account_and_scheduler(client, studio, tmp_path):
    status, data = client.post("/api/direct/import")
    assert status == 400 and "no Instagram account connected" in data["errors"][0]
    old_config(tmp_path)
    status, data = client.post("/api/direct/import")
    assert status == 200 and data["username"] == "old.acct" and "old-token-1111" not in json.dumps(data)
    d = load_settings(studio).direct
    assert (d.instagram.token, d.instagram.user_id, d.scheduler_url, d.scheduler_key) == (
        "old-token-1111", "9", "https://old.example.cloud", "old-key-2222")
    _, data = client.post("/api/direct/disconnect")
    assert data["username"] == "" and data["scheduler_url"] == "https://old.example.cloud"
    assert load_settings(studio).direct.instagram.token == ""


def test_connect_route_checks_the_token_and_keeps_an_existing_scheduler(client, connected, tmp_path, monkeypatch):
    old_config(tmp_path)
    monkeypatch.setattr(direct, "connect", lambda token: InstagramAccount(token=token, user_id="5", username="fresh"))
    status, data = client.post("/api/direct/connect", {"token": "IGQfresh-0000"})
    assert status == 200 and data["username"] == "fresh" and data["token_hint"] == "••••0000"
    d = load_settings(connected).direct
    assert (d.instagram.token, d.scheduler_url) == ("IGQfresh-0000", "https://sched.example.cloud")

    def refuse(token):
        raise direct.DirectError("Instagram didn't accept that token: nope")

    monkeypatch.setattr(direct, "connect", refuse)
    status, data = client.post("/api/direct/connect", {"token": "bad"})
    assert status == 400 and "nope" in data["errors"][0]
    assert load_settings(connected).direct.instagram.username == "fresh"


def test_the_send_route_posts_direct_in_a_job(client, connected, monkeypatch):
    entry = queued(connected, direct_id="").model_copy(update={"status": "planned", "channel": "postiz"})
    save_schedule(connected, [entry])
    seen = {}

    def fake(root, e, *, now=False, progress=None, **kw):
        seen["now"] = now
        return e.model_copy(update={"status": "posted", "channel": "direct", "link": "https://www.instagram.com/reel/z/"})

    monkeypatch.setattr(schedule, "send_direct", fake)
    status, data = client.post("/api/schedule/direct", {"id": entry.id, "now": True})
    assert status == 200
    assert client.wait_job(data["job"]["id"])["status"] == "done"
    saved = load_schedule(connected)[0]
    assert seen == {"now": True} and (saved.status, saved.link) == ("posted", "https://www.instagram.com/reel/z/")


def test_the_page_asks_the_scheduler_at_most_once_a_minute(client, connected, monkeypatch):
    calls = []
    monkeypatch.setattr(schedule, "sync_direct", lambda root: calls.append(root))
    api_schedule._synced.clear()
    client.get("/api/schedule")
    client.get("/api/schedule")
    assert len(calls) == 1
