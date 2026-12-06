"""Regression tests for the final whole-branch review (I1-I3 and the must-fix minors)."""

import http.server
import json
import os
import threading
import time
from pathlib import Path

import pytest

from reelcut.export import ExportResult
from reelcut.studio import app as app_mod
from reelcut.studio import render as studio_render
from reelcut.studio.api_reels import _summary
from reelcut.studio.postiz import Client, PostizError
from reelcut.studio.settings import PostizSettings, Settings, load_settings, save_settings

UI = Path(app_mod.__file__).parent / "ui"


# I1
def test_serve_survives_an_agents_md_write_failure(studio, monkeypatch, capsys):
    def boom(root):
        raise OSError("read-only file system")

    class Reached(Exception):
        pass

    def stop(root, port):
        raise Reached

    monkeypatch.setattr("reelcut.studio.context.ensure_agents_md", boom)
    monkeypatch.setattr(app_mod, "make_server", stop)
    with pytest.raises(Reached):
        app_mod.serve(studio, 0)
    assert "could not write AGENTS.md" in capsys.readouterr().err


# I2
@pytest.mark.parametrize("url", [
    "http://localhost@evil.example", "http://localhost.evil.example", "http://127.0.0.1.evil.example",
    "http://example.com", "https://user:pw@example.com", "https://user@example.com", "ftp://example.com",
    "https://", "http://localhost:notaport"])
def test_postiz_url_refuses_lookalikes(url):
    with pytest.raises(ValueError):
        PostizSettings(base_url=url)


@pytest.mark.parametrize("url", [
    "https://api.postiz.com/public/v1", "http://localhost:5000/public/v1", "http://127.0.0.1:5000",
    "http://[::1]:5000/x", "https://my.server.example/api"])
def test_postiz_url_accepts_real_hosts(url):
    assert PostizSettings(base_url=url).base_url == url


def test_postiz_redirect_is_an_error_and_never_followed():
    seen = []

    class Target(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            seen.append(self.headers.get("Authorization"))
            self.send_response(200)
            self.end_headers()
            self.wfile.write(b"[]")

        def log_message(self, *a):
            pass

    target = http.server.HTTPServer(("127.0.0.1", 0), Target)

    class Redirect(Target):
        def do_GET(self):
            self.send_response(302)
            self.send_header("Location", f"http://127.0.0.1:{target.server_port}/integrations")
            self.end_headers()

    first = http.server.HTTPServer(("127.0.0.1", 0), Redirect)
    for srv in (target, first):
        threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        client = Client(PostizSettings(base_url=f"http://127.0.0.1:{first.server_port}", api_key="k"))
        with pytest.raises(PostizError, match="redirected"):
            client.integrations()
    finally:
        for srv in (target, first):
            srv.shutdown()
            srv.server_close()
    assert seen == []  # the key never reached the redirect target


# I3
@pytest.mark.parametrize("content", [
    '{"postiz": {"base_url": "http://evil.example"}}', "not json {", '{"slots": []}', b"\xff\xfe"])
def test_invalid_settings_fall_back_to_defaults_and_keep_a_copy(studio, content, capsys):
    path = studio / "settings.json"
    path.write_bytes(content if isinstance(content, bytes) else content.encode())
    assert load_settings(studio) == Settings()
    assert (studio / "settings.json.bad").exists()
    assert "settings.json is invalid" in capsys.readouterr().err


def test_extra_postiz_key_is_ignored(studio):
    (studio / "settings.json").write_text(json.dumps({"postiz": {"api_key": "k", "future_field": 1}}))
    assert load_settings(studio).postiz.api_key == "k"


def test_pages_and_context_survive_a_bad_settings_file(studio, client):
    (studio / "settings.json").write_text('{"slots": "nope"}')
    for path in ("/api/schedule", "/api/results", "/api/media", "/api/settings"):
        status, data = client.get(path)
        assert status == 200 and data["ok"], path
    from reelcut.studio.context import build_pack
    assert build_pack(studio)


def test_saving_settings_overwrites_a_bad_file(studio, client):
    (studio / "settings.json").write_text("{broken")
    status, data = client.post("/api/settings", {"postiz": {"api_key": "newkey"}})
    assert status == 200 and data["ok"]
    assert load_settings(studio).postiz.api_key == "newkey"
    assert (studio / "settings.json.bad").read_text() == "{broken"


# Task 7 minor
def test_empty_number_field_is_not_saved():
    src = (UI / "reels.js").read_text()
    save = src[src.index("async function save(input)"):]
    guard = save.index('trim() === ""')
    assert guard < save.index("Number(value)")
    assert "return;" in save[guard:save.index("Number(value)")]


# idle shutdown
def test_idle_shutdown_waits_for_running_jobs(studio):
    httpd, app = app_mod.make_server(studio, 0)
    httpd.server_close()
    app.last_seen = time.monotonic() - app_mod.IDLE_SHUTDOWN_S - 5
    assert app_mod.idle_too_long(app)
    release = threading.Event()
    job = app.jobs.start("render", "x", lambda j: release.wait(10) and None, 60)
    try:
        assert not app_mod.idle_too_long(app)
    finally:
        release.set()
    for _ in range(100):
        if app.jobs.get(job.id).status != "running":
            break
        time.sleep(0.05)
    time.sleep(0.1)
    assert app_mod.idle_too_long(app)


def test_foreign_host_does_not_keep_the_server_alive(studio):
    import http.client
    httpd, app = app_mod.make_server(studio, 0)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    try:
        app.last_seen = 0
        conn = http.client.HTTPConnection("127.0.0.1", app.port, timeout=10)
        conn.request("GET", "/api/ping", headers={"Host": "evil.example"})
        assert conn.getresponse().status == 403
        assert app.last_seen == 0
    finally:
        httpd.shutdown()
        httpd.server_close()


# stale render
def test_spec_saved_during_render_leaves_the_reel_needing_a_render(studio, media):
    import shutil
    shutil.copy(media["landscape"], studio / "media/landscape.mp4")
    folder = studio / "reels/demo"
    folder.mkdir(parents=True)
    spec = folder / "spec.json"
    spec.write_text(json.dumps({"title": "Demo", "platform": "instagram",
                                "clips": [{"file": "landscape.mp4", "end": 2.0}],
                                "post": {"caption": "Hi"}}))
    os.utime(spec, ns=(1_000_000_000, 1_000_000_000))

    def export_while_editing(project, output, *, width, progress, timeout):
        Path(output).parent.mkdir(parents=True, exist_ok=True)
        Path(output).write_bytes(b"mp4")
        os.utime(output, None)  # finishes "now"
        spec.write_text(spec.read_text() + " ")  # the AI saves the spec mid-render
        os.utime(spec, ns=(1_000_000_001, 1_000_000_001))  # ...a moment after the render began
        return ExportResult(str(output), "libx264", 1.0, [])

    assert studio_render.render_reel(studio, "demo", export_fn=export_while_editing).ok
    item, _, _ = _summary(studio, "demo")
    assert item["stale"] is True and item["status"] != "rendered"


def test_untouched_spec_leaves_the_render_fresh(studio, media):
    import shutil
    shutil.copy(media["landscape"], studio / "media/landscape.mp4")
    folder = studio / "reels/demo"
    folder.mkdir(parents=True)
    (folder / "spec.json").write_text(json.dumps({"title": "Demo", "platform": "instagram",
                                                  "clips": [{"file": "landscape.mp4", "end": 2.0}],
                                                  "post": {"caption": "Hi"}}))

    def export(project, output, *, width, progress, timeout):
        Path(output).parent.mkdir(parents=True, exist_ok=True)
        Path(output).write_bytes(b"mp4")
        return ExportResult(str(output), "libx264", 1.0, [])

    assert studio_render.render_reel(studio, "demo", export_fn=export).ok
    item, _, _ = _summary(studio, "demo")
    assert item["stale"] is False and item["status"] == "rendered"
