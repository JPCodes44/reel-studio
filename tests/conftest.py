"""Synthetic media made once per test session with ffmpeg's built-in sources."""

from __future__ import annotations

import subprocess
import urllib.parse
import urllib.request
from pathlib import Path

import pytest


def _ffmpeg(*args: str) -> None:
    subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", *args], check=True, timeout=120)


@pytest.fixture(scope="session")
def media(tmp_path_factory) -> dict[str, str]:
    d: Path = tmp_path_factory.mktemp("media")
    files = {
        "landscape": d / "landscape.mp4",
        "portrait": d / "portrait.mp4",
        "silent": d / "silent.mp4",
        "photo": d / "photo.png",
        "song": d / "song.m4a",
        "mask": d / "mask.mp4",
        "rotated": d / "rotated.mp4",
        "upright": d / "upright.mp4",
    }
    _ffmpeg("-f", "lavfi", "-i", "testsrc2=size=1280x720:rate=30:duration=4",
            "-f", "lavfi", "-i", "sine=frequency=440:duration=4",
            "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", "-shortest", str(files["landscape"]))
    _ffmpeg("-f", "lavfi", "-i", "smptehdbars=size=720x1280:rate=30:duration=4",
            "-f", "lavfi", "-i", "sine=frequency=660:duration=4",
            "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", "-shortest", str(files["portrait"]))
    _ffmpeg("-f", "lavfi", "-i", "testsrc=size=1080x1920:rate=30:duration=3",
            "-c:v", "libx264", "-pix_fmt", "yuv420p", str(files["silent"]))
    _ffmpeg("-f", "lavfi", "-i", "mandelbrot=size=1200x1600", "-frames:v", "1", str(files["photo"]))
    _ffmpeg("-f", "lavfi", "-i", "sine=frequency=220:duration=12", "-c:a", "aac", str(files["song"]))
    # A white disc on black: stands in for a person mask.
    _ffmpeg("-f", "lavfi", "-i", "color=black:size=1280x720:rate=30:duration=4",
            "-vf", "geq=lum='if(lt(hypot(X-640,Y-360),250),255,0)':cb=128:cr=128",
            "-c:v", "libx264", "-pix_fmt", "yuv420p", str(files["mask"]))
    # A phone-style file: stored 1280x720, with a display matrix saying "turn 90 degrees".
    _ffmpeg("-display_rotation", "90", "-i", str(files["landscape"]), "-c", "copy", str(files["rotated"]))
    # The same picture already turned upright by plain ffmpeg: the reference for the rotated one.
    _ffmpeg("-i", str(files["rotated"]), "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "copy",
            str(files["upright"]))
    return {k: str(v) for k, v in files.items()}


@pytest.fixture(autouse=True)
def _isolated_studio(tmp_path, monkeypatch):
    """Every test gets its own Reel Studio workspace and no network: nothing touches ~/ReelStudio or posts live."""
    monkeypatch.setenv("REELCUT_HOME", str(tmp_path / "studio-home"))
    monkeypatch.setenv("REELCUT_AGENTS_HOME", str(tmp_path / "agents-home"))  # skills are never linked into the real home
    monkeypatch.setattr("reelcut.studio.direct.OLD_CONFIG", tmp_path / "old-reelcut")  # never the real accounts
    monkeypatch.setattr("reelcut.studio.higgsfield.ACCOUNT", tmp_path / "old-reelcut/higgsfield.json")
    monkeypatch.setattr("reelcut.studio.modalusage.CONFIG", tmp_path / "no-modal.toml")  # never the real Modal account

    def no_network(*args, **kwargs):
        raise AssertionError("tests must not use the network")

    monkeypatch.setattr("urllib.request.urlopen", no_network)

    real_open = urllib.request.OpenerDirector.open

    def loopback_only(self, fullurl, *args, **kwargs):  # openers bypass urlopen, so guard them too
        host = urllib.parse.urlsplit(fullurl if isinstance(fullurl, str) else fullurl.full_url).hostname
        if host not in ("127.0.0.1", "localhost", "::1"):
            raise AssertionError("tests must not use the network")
        return real_open(self, fullurl, *args, **kwargs)

    monkeypatch.setattr(urllib.request.OpenerDirector, "open", loopback_only)


@pytest.fixture
def studio():
    """The test's workspace, with its folders made."""
    from reelcut.studio import workspace

    return workspace.ensure()


class StudioClient:
    """Talks to a running Reel Studio server like the page does (Host header, X-RS on POST)."""

    def __init__(self, app):
        self.app = app

    def _call(self, method, path, body=None):
        import http.client
        import json

        conn = http.client.HTTPConnection("127.0.0.1", self.app.port, timeout=30)
        headers = {"Host": f"127.0.0.1:{self.app.port}"}
        data = None
        if method == "POST":
            headers.update({"X-RS": "1", "Content-Type": "application/json"})
            data = json.dumps(body or {})
        conn.request(method, path, body=data, headers=headers)
        r = conn.getresponse()
        raw = r.read()
        conn.close()
        try:
            return r.status, json.loads(raw)
        except ValueError:
            return r.status, raw

    def get(self, path):
        return self._call("GET", path)

    def post(self, path, body=None):
        return self._call("POST", path, body)

    def wait_job(self, job_id, timeout=30.0):
        import time

        end = time.time() + timeout
        while time.time() < end:
            _, data = self.get(f"/api/job?id={job_id}")
            if data["job"]["status"] != "running":
                return data["job"]
            time.sleep(0.05)
        raise AssertionError("job never finished")


@pytest.fixture
def client(studio):
    import threading

    from reelcut.studio.app import make_server

    httpd, app = make_server(studio, 0)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    yield StudioClient(app)
    httpd.shutdown()
    httpd.server_close()
