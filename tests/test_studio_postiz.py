import datetime as dt
import io
import json
import os
import time
import urllib.error
from pathlib import Path

import pytest

from reelcut.studio import postiz
from reelcut.studio.postiz import Client, PostizError, build_post, schedule_reel, to_utc_iso
from reelcut.studio.settings import Channel, PostizSettings

FIX = Path(__file__).parent / "fixtures/postiz"


def recorded(name):
    return (FIX / name).read_bytes()


class Recorder:
    """A fake transport: returns recorded bodies in order and remembers every request."""

    def __init__(self, *responses):
        self.responses = list(responses)
        self.requests = []

    def __call__(self, req, timeout):
        self.requests.append({"method": req.get_method(), "url": req.full_url, "timeout": timeout, "body": req.data,
                              "headers": {k.lower(): v for k, v in req.header_items()}})
        r = self.responses.pop(0)
        if isinstance(r, Exception):
            raise r
        return r


def http_error(code, body=b'{"msg": "nope"}'):
    return urllib.error.HTTPError("https://api.postiz.com/public/v1/x", code, "err", {}, io.BytesIO(body))


CFG = PostizSettings(api_key="key-1234", channels={"tiktok": Channel(id="int-tt-1", name="My TikTok"),
                                                   "youtube": Channel(id="int-yt-1", name="My Channel")})
WHEN = "2030-01-02T09:00"
FIXED_NOW = lambda: dt.datetime(2026, 12, 6, 12, 0)  # noqa: E731


@pytest.fixture
def video(tmp_path):
    p = tmp_path / "reel.mp4"
    p.write_bytes(b"\x00\x00\x00\x18ftypmp42 fake video")
    return p


def test_integrations(monkeypatch):
    rec = Recorder(recorded("integrations.json"))
    chans = Client(CFG, rec).integrations()
    assert [(c["id"], c["platform"]) for c in chans] == [
        ("int-tt-1", "tiktok"), ("int-ig-1", "instagram"), ("int-yt-1", "youtube"), ("int-fb-1", "facebook"),
        ("int-x-1", None)]
    assert chans[3]["disabled"] is True
    req = rec.requests[0]
    assert (req["method"], req["url"], req["timeout"]) == ("GET", "https://api.postiz.com/public/v1/integrations", 60)
    assert req["headers"]["authorization"] == "key-1234"  # the raw key, no "Bearer"


def test_upload_is_multipart_with_a_long_timeout(video):
    rec = Recorder(recorded("upload.json"))
    assert Client(CFG, rec).upload(video) == {"id": "up-123", "path": "https://uploads.postiz.com/2026/12/06/reel.mp4"}
    req = rec.requests[0]
    assert req["timeout"] == 600 and req["headers"]["content-type"].startswith("multipart/form-data; boundary=rs")
    assert b'filename="reel.mp4"' in req["body"] and b"Content-Type: video/mp4" in req["body"]
    assert b"fake video" in req["body"]


def test_schedule_reel_to_two_platforms(video):
    rec = Recorder(recorded("upload.json"), recorded("posts.json"))
    posts = schedule_reel(Client(CFG, rec), video, ["tiktok", "youtube"], "Caption #a", "My title", WHEN,
                          first_comment="Link in bio", clock=FIXED_NOW)
    assert posts == [{"id": "post-tt-1", "integration": "int-tt-1", "platform": "tiktok"},
                     {"id": "post-yt-1", "integration": "int-yt-1", "platform": "youtube"}]
    payload = json.loads(rec.requests[1]["body"])
    assert (payload["type"], payload["date"], payload["shortLink"]) == ("schedule", to_utc_iso(WHEN), False)
    tt, yt = payload["posts"]
    assert tt["integration"] == {"id": "int-tt-1"}
    assert tt["value"] == [{"content": "Caption #a", "image": [{"id": "up-123", "path": "https://uploads.postiz.com/2026/12/06/reel.mp4"}]},
                           {"content": "Link in bio", "image": []}]
    assert tt["settings"]["__type"] == "tiktok" and tt["settings"]["content_posting_method"] == "UPLOAD"
    assert tt["settings"]["privacy_level"] == "PUBLIC_TO_EVERYONE"
    assert yt["settings"] == {"__type": "youtube", "title": "My title", "type": "public",
                              "selfDeclaredMadeForKids": "no", "tags": []}


def test_provider_settings_for_instagram_and_facebook():
    assert postiz.provider_settings("instagram", CFG, "t") == {"__type": "instagram", "post_type": "post", "collaborators": []}
    assert postiz.provider_settings("facebook", CFG, "t") == {"__type": "facebook"}
    assert len(postiz.provider_settings("tiktok", CFG, "x" * 200)["title"]) == 90


def test_post_now_skips_the_time_check(video):
    rec = Recorder(recorded("upload.json"), recorded("posts.json"))
    schedule_reel(Client(CFG, rec), video, ["tiktok"], "c", "t", "2000-01-01T00:00", now=True, clock=FIXED_NOW)
    payload = json.loads(rec.requests[1]["body"])
    assert payload["type"] == "now" and payload["date"] == to_utc_iso("2026-12-06T12:00")


@pytest.mark.parametrize("cfg,platforms,when,match", [
    (PostizSettings(), ["tiktok"], WHEN, "No Postiz API key"),
    (CFG, ["instagram"], WHEN, "Pick your instagram channel"),
    (CFG, [], WHEN, "Pick at least one platform"),
    (CFG, ["tiktok"], "2020-01-01T09:00", "in the past"),
])
def test_refusals_before_any_request(video, cfg, platforms, when, match):
    rec = Recorder()
    with pytest.raises(PostizError, match=match):
        schedule_reel(Client(cfg, rec), video, platforms, "c", "t", when, clock=FIXED_NOW)
    assert rec.requests == []


def test_missing_video(tmp_path):
    with pytest.raises(PostizError, match="Render the reel"):
        schedule_reel(Client(CFG, Recorder()), tmp_path / "none.mp4", ["tiktok"], "c", "t", WHEN, clock=FIXED_NOW)


@pytest.mark.parametrize("error,match", [
    (http_error(401), "Postiz 401 API key rejected"),
    (http_error(429), "rate limit"),
    (urllib.error.URLError("no route"), "Can't reach Postiz"),
    (TimeoutError(), "didn't answer within 60 s"),
])
def test_transport_errors(error, match):
    with pytest.raises(PostizError, match=match):
        Client(CFG, Recorder(error)).integrations()


def test_bad_responses(video):
    with pytest.raises(PostizError, match="isn't JSON"):
        Client(CFG, Recorder(b"<html>")).integrations()
    with pytest.raises(PostizError, match="unexpected /integrations"):
        Client(CFG, Recorder(b"{}")).integrations()
    with pytest.raises(PostizError, match="unexpected /upload"):
        Client(CFG, Recorder(b'{"id": "x"}')).upload(video)
    with pytest.raises(PostizError, match="no post id"):
        Client(CFG, Recorder(b"[]")).create({})


def test_delete_treats_404_as_done():
    Client(CFG, Recorder(http_error(404))).delete("post-1")
    with pytest.raises(PostizError, match="500"):
        Client(CFG, Recorder(http_error(500))).delete("post-1")
    rec = Recorder(b"")
    Client(CFG, rec).delete("post-1")
    assert (rec.requests[0]["method"], rec.requests[0]["url"]) == ("DELETE", "https://api.postiz.com/public/v1/posts/post-1")


def test_utc_conversion():
    old = os.environ.get("TZ")
    os.environ["TZ"] = "America/Toronto"
    time.tzset()
    try:
        assert to_utc_iso("2026-12-01T07:30") == "2026-12-01T12:30:00.000Z"
    finally:  # put the zone back by hand: monkeypatch would restore TZ without calling tzset()
        if old is None:
            os.environ.pop("TZ", None)
        else:
            os.environ["TZ"] = old
        time.tzset()


def test_the_real_transport_is_blocked_in_tests():
    with pytest.raises(AssertionError, match="network"):
        Client(CFG).integrations()


def test_build_post_without_a_first_comment():
    post = build_post(CFG, ["tiktok"], WHEN, "c", "t", {"id": "u", "path": "p"})
    assert post["posts"][0]["value"] == [{"content": "c", "image": [{"id": "u", "path": "p"}]}]


def test_delete_does_not_mistake_a_404_in_the_body_for_a_404_status():
    with pytest.raises(PostizError, match="500") as e:
        Client(CFG, Recorder(http_error(500, b"<html>error 404 request 404404</html>"))).delete("post-1")
    assert e.value.status == 500


def test_delete_quotes_the_post_id():
    rec = Recorder(b"")
    Client(CFG, rec).delete("a/b?c#d")
    assert rec.requests[0]["url"] == "https://api.postiz.com/public/v1/posts/a%2Fb%3Fc%23d"
