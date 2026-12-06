import http.client
import json
import threading
import time

import pytest

from reelcut.cli import build_parser
from reelcut.studio import app as app_mod
from reelcut.studio import routes
from reelcut.studio.app import make_server


@pytest.fixture
def server(studio):
    httpd, app = make_server(studio, 0)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    yield app
    httpd.shutdown()
    httpd.server_close()


def request(app, method, path, body=None, headers=None, host=None):
    conn = http.client.HTTPConnection("127.0.0.1", app.port, timeout=10)
    h = {"Host": host or f"127.0.0.1:{app.port}"}
    data = None
    if body is not None:
        data = body if isinstance(body, (bytes, str)) else json.dumps(body)
        h["Content-Type"] = "application/json"
    h.update(headers or {})
    conn.request(method, path, body=data, headers=h)
    r = conn.getresponse()
    out = r.status, {k.lower(): v for k, v in r.getheaders()}, r.read()
    conn.close()
    return out


def post(app, path, body=None, **kw):
    return request(app, "POST", path, body if body is not None else {}, headers={"X-RS": "1"}, **kw)


def test_index_and_ui_files(server):
    status, headers, body = request(server, "GET", "/")
    assert status == 200 and b"Reel Studio" in body and b"/ui/app.js" in body
    status, headers, _ = request(server, "GET", "/ui/app.js")
    assert status == 200 and headers["content-type"].startswith("text/javascript")
    assert request(server, "GET", "/ui/style.css")[0] == 200
    assert request(server, "GET", "/ui/missing.js")[0] == 404
    assert request(server, "GET", "/ui/../app.py")[0] == 404


@pytest.mark.parametrize("host", ["evil.com", "evil.com:8766", "127.0.0.1:1", "localhost"])
def test_foreign_host_is_refused(server, host):
    assert request(server, "GET", "/api/ping", host=host)[0] == 403
    assert post(server, "/api/ping", host=host)[0] == 403


def test_localhost_host_is_fine(server):
    assert request(server, "GET", "/api/ping", host=f"localhost:{server.port}")[0] == 200


def test_post_needs_the_x_rs_header(server, monkeypatch):
    monkeypatch.setitem(routes.POST, "/api/test-echo", lambda app, body: {"ok": True, "got": body})
    assert request(server, "POST", "/api/test-echo", {"a": 1})[0] == 403
    status, _, body = post(server, "/api/test-echo", {"a": 1})
    assert status == 200 and json.loads(body) == {"ok": True, "got": {"a": 1}}


def test_unknown_endpoint_and_bad_bodies(server, monkeypatch):
    monkeypatch.setitem(routes.POST, "/api/test-echo", lambda app, body: {"ok": True})
    assert post(server, "/api/nope")[0] == 404
    assert request(server, "GET", "/api/nope")[0] == 404
    assert post(server, "/api/test-echo", "not json")[0] == 400
    assert post(server, "/api/test-echo", "[1, 2]")[0] == 400


def test_handler_errors(server, monkeypatch):
    def bad(app, body):
        raise ValueError("that reel doesn't exist")

    def crash(app, body):
        raise KeyError("x")

    monkeypatch.setitem(routes.POST, "/api/test-bad", bad)
    monkeypatch.setitem(routes.POST, "/api/test-crash", crash)
    status, _, body = post(server, "/api/test-bad")
    assert status == 400 and json.loads(body) == {"ok": False, "errors": ["that reel doesn't exist"]}
    status, _, body = post(server, "/api/test-crash")
    assert status == 500 and json.loads(body)["ok"] is False


def test_theme_fallback_and_file(server, monkeypatch, tmp_path):
    monkeypatch.setattr(app_mod, "THEME_FILE", tmp_path / "missing.toml")
    data = json.loads(request(server, "GET", "/api/theme")[2])
    assert data["background"] == "#16161A"
    theme = tmp_path / "colors.toml"
    theme.write_text('background = "#000000"\naccent = "#123456"\n')
    monkeypatch.setattr(app_mod, "THEME_FILE", theme)
    data = json.loads(request(server, "GET", "/api/theme")[2])
    assert (data["background"], data["accent"], data["foreground"]) == ("#000000", "#123456", "#E8E6E3")


@pytest.fixture
def video(studio):
    out = studio / "reels/demo/out"
    out.mkdir(parents=True)
    (out / "reel.mp4").write_bytes(bytes(range(256)) * 4)
    return out / "reel.mp4"


def test_files_full_and_ranges(server, video):
    status, headers, body = request(server, "GET", "/files/reels/demo/out/reel.mp4")
    assert status == 200 and len(body) == 1024 and headers["accept-ranges"] == "bytes"
    assert headers["content-type"] == "video/mp4"
    status, headers, body = request(server, "GET", "/files/reels/demo/out/reel.mp4", headers={"Range": "bytes=10-19"})
    assert status == 206 and headers["content-range"] == "bytes 10-19/1024" and body == bytes(range(10, 20))
    status, _, body = request(server, "GET", "/files/reels/demo/out/reel.mp4", headers={"Range": "bytes=-5"})
    assert status == 206 and body == bytes(range(251, 256))
    status, _, body = request(server, "GET", "/files/reels/demo/out/reel.mp4", headers={"Range": "bytes=1000-"})
    assert status == 206 and len(body) == 24
    assert request(server, "GET", "/files/reels/demo/out/reel.mp4", headers={"Range": "bytes=2000-"})[0] == 416
    assert request(server, "GET", "/files/reels/demo/out/reel.mp4?v=123")[0] == 200


def test_files_outside_the_whitelist(server, video, studio, tmp_path):
    (studio / "reels/demo/spec.json").write_text("{}")
    (studio / "settings.json").write_text("{}")
    for path in ["/files/reels/demo/spec.json", "/files/settings.json", "/files/../settings.json",
                 "/files/reels/demo/out/../spec.json", "/files/reels/demo/out/other.mp4"]:
        assert request(server, "GET", path)[0] == 404, path
    secret = tmp_path / "secret.jpg"
    secret.write_bytes(b"secret")
    (studio / "reels/demo/out/poster.jpg").symlink_to(secret)
    assert request(server, "GET", "/files/reels/demo/out/poster.jpg")[0] == 404


def test_jobs_routes(server):
    job = server.jobs.start("test", "k", lambda job: {"ok": True, "n": 1}, 10)
    for _ in range(100):
        data = json.loads(request(server, "GET", f"/api/job?id={job.id}")[2])
        if data["job"]["status"] != "running":
            break
        time.sleep(0.02)
    assert data["job"]["status"] == "done" and data["job"]["result"]["n"] == 1
    assert json.loads(request(server, "GET", "/api/jobs")[2])["jobs"][0]["id"] == job.id
    assert request(server, "GET", "/api/job?id=nope")[0] == 400


def test_requests_count_as_activity(server):
    server.last_seen = 0
    request(server, "GET", "/api/ping")
    assert server.last_seen > 0


def test_app_command_defaults_to_port_8766():
    assert build_parser().parse_args(["app"]).port == 8766


def test_negative_content_length_is_refused(server, monkeypatch):
    monkeypatch.setitem(routes.POST, "/api/test-echo", lambda app, body: {"ok": True})
    assert request(server, "POST", "/api/test-echo", "{}", headers={"X-RS": "1", "Content-Length": "-1"})[0] == 400
    assert request(server, "POST", "/api/test-echo", "{}", headers={"X-RS": "1", "Content-Length": "abc"})[0] == 400
