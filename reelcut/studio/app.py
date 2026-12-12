"""The Reel Studio window: a stdlib HTTP server on 127.0.0.1 plus a single-page UI (ui/).

Security model, as in CarouselStudio: binds 127.0.0.1 only, rejects foreign Host headers (DNS
rebinding), and every state-changing request must carry the `X-RS` header, which a cross-origin
page cannot send without a CORS preflight this server never approves.
"""

from __future__ import annotations

import importlib
import json
import re
import subprocess
import sys
import threading
import time
import tomllib
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from importlib import resources
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, unquote, urlparse

from pydantic import ValidationError

from ..export import ExportError
from ..media import MediaError
from . import probecache, routes, workspace
from .jobs import Jobs
from .routes import App, FileReply

PAGE_MODULES: tuple[str, ...] = ("api_reels", "api_media", "api_download", "api_schedule", "api_results", "api_workflows", "api_storyboards", "api_higgsfield", "api_ui")  # page API modules, imported for their route registrations
IDLE_SHUTDOWN_S = 30 * 60  # the UI pings every 30 s; with no window open the server exits
THEME_FILE = Path.home() / ".local/state/omarchy/current/theme/colors.toml"
ICON = Path(__file__).resolve().parents[2] / "assets/icon.png"
MAX_BODY = 1 << 20  # JSON only; nothing is uploaded through the window
FILES = re.compile(r"^(reels/[a-z0-9][a-z0-9-]{0,63}/out/(reel\.mp4|draft\.mp4|poster\.jpg|frame-[0-9]+\.[0-9]{2}\.png)"
                   r"|\.cache/thumbs/[0-9a-f]{40}\.jpg)$")
UI_NAME = re.compile(r"^[a-z]+\.(js|css)$")
CTYPES = {".mp4": "video/mp4", ".jpg": "image/jpeg", ".png": "image/png", ".js": "text/javascript; charset=utf-8",
          ".css": "text/css; charset=utf-8", ".html": "text/html; charset=utf-8"}
ERRORS: tuple[type[BaseException], ...] = (ValueError, ValidationError, OSError, subprocess.SubprocessError,
                                           MediaError, ExportError)


def theme() -> dict[str, str]:
    fallback = {
        "background": "#16161A", "foreground": "#E8E6E3", "accent": "#FF5A36", "muted": "#7A7873",
        "dark_foreground": "#9A978F", "dark_background": "#111114", "lighter_background": "#1F1F24",
        "selection": "#2A2A31", "red": "#E5534B", "yellow": "#D9A21B", "green": "#57AB5A", "mode": "dark",
    }
    try:
        data = tomllib.loads(THEME_FILE.read_text())
    except (OSError, tomllib.TOMLDecodeError):
        return fallback
    return {k: str(data.get(k, v)) for k, v in fallback.items()}


@routes.get("/api/ping")
def _ping(app: App, query: dict[str, str]) -> dict[str, Any]:
    return {"ok": True}


@routes.get("/api/theme")
def _theme(app: App, query: dict[str, str]) -> dict[str, Any]:
    return {"ok": True, **theme()}


@routes.get("/api/jobs")
def _jobs(app: App, query: dict[str, str]) -> dict[str, Any]:
    return {"ok": True, "jobs": app.jobs.list()}


@routes.get("/api/job")
def _job(app: App, query: dict[str, str]) -> dict[str, Any]:
    job = app.jobs.get(query.get("id", ""))
    if job is None:
        raise ValueError("no such job")
    return {"ok": True, "job": job.view()}


def make_handler(app: App) -> type[BaseHTTPRequestHandler]:
    class Handler(BaseHTTPRequestHandler):
        server_version = "ReelStudio"

        def log_message(self, format: str, *args: Any) -> None:  # quiet
            return

        def _send(self, status: int, body: bytes, ctype: str) -> None:
            self.send_response(status)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.end_headers()
            self.wfile.write(body)

        def _json(self, data: Any, status: int = 200) -> None:
            self._send(status, json.dumps(data).encode(), "application/json")

        def _not_found(self) -> None:
            self._send(HTTPStatus.NOT_FOUND, b"not found", "text/plain")

        def _guard(self) -> bool:
            if self.headers.get("Host") not in {f"127.0.0.1:{app.port}", f"localhost:{app.port}"}:
                self._send(HTTPStatus.FORBIDDEN, b"forbidden host", "text/plain")
                return False
            app.last_seen = time.monotonic()  # only real requests keep the server alive
            return True

        def do_GET(self) -> None:
            if not self._guard():
                return
            url = urlparse(self.path)
            path = url.path
            query = {k: v[-1] for k, v in parse_qs(url.query).items()}
            try:
                if path in ("/", "/index.html"):
                    self._ui("index.html")
                elif path.startswith("/ui/"):
                    name = path.removeprefix("/ui/")
                    self._ui(name) if UI_NAME.match(name) else self._not_found()
                elif path == "/favicon.png":
                    self._send_file(ICON, "image/png") if ICON.is_file() else self._not_found()
                elif path.startswith("/files/"):
                    self._workspace_file(unquote(path.removeprefix("/files/")))
                elif path in routes.GET:
                    reply = routes.GET[path](app, query)
                    if isinstance(reply, FileReply):
                        self._send_file(reply.path, reply.ctype)
                    else:
                        self._json(reply)
                else:
                    self._not_found()
            except ERRORS as e:
                self._json({"ok": False, "errors": [str(e)]}, 400)
            except Exception as e:  # never leave the page hanging on a crashed handler
                self._json({"ok": False, "errors": [f"unexpected error: {e}"]}, 500)

        def _ui(self, name: str) -> None:
            try:
                data = resources.files("reelcut.studio").joinpath("ui", name).read_bytes()
            except OSError:
                self._not_found()
                return
            self._send(200, data, CTYPES[Path(name).suffix])

        def _workspace_file(self, rel: str) -> None:
            if not FILES.match(rel):
                self._not_found()
                return
            root = app.root.resolve()
            target = (root / rel).resolve()
            if root not in target.parents or not target.is_file():
                self._not_found()
                return
            self._send_file(target, CTYPES[target.suffix])

        def _send_file(self, path: Path, ctype: str) -> None:
            size = path.stat().st_size
            start, end, status = 0, size - 1, 200
            rng = self.headers.get("Range")
            if rng:
                m = re.fullmatch(r"bytes=(\d*)-(\d*)", rng.strip())
                if m and m.group(1):
                    start = int(m.group(1))
                    end = min(int(m.group(2)), size - 1) if m.group(2) else size - 1
                elif m and m.group(2):
                    start = max(0, size - int(m.group(2)))
                if not m or not (m.group(1) or m.group(2)) or start > end or start >= size:
                    self.send_response(HTTPStatus.REQUESTED_RANGE_NOT_SATISFIABLE)
                    self.send_header("Content-Range", f"bytes */{size}")
                    self.send_header("Content-Length", "0")
                    self.end_headers()
                    return
                status = 206
            self.send_response(status)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(end - start + 1))
            self.send_header("Accept-Ranges", "bytes")
            self.send_header("Cache-Control", "no-cache")
            self.send_header("X-Content-Type-Options", "nosniff")
            if status == 206:
                self.send_header("Content-Range", f"bytes {start}-{end}/{size}")
            self.end_headers()
            try:
                with path.open("rb") as f:
                    f.seek(start)
                    remaining = end - start + 1
                    while remaining > 0:
                        chunk = f.read(min(1 << 16, remaining))
                        if not chunk:
                            break
                        self.wfile.write(chunk)
                        remaining -= len(chunk)
            except (BrokenPipeError, ConnectionResetError):
                pass  # the video element cancels requests whenever it seeks

        def do_POST(self) -> None:
            if not self._guard():
                return
            if self.headers.get("X-RS") != "1":
                self._send(HTTPStatus.FORBIDDEN, b"missing X-RS header", "text/plain")
                return
            path = urlparse(self.path).path
            handler = routes.POST.get(path)
            if handler is None:
                self._json({"ok": False, "errors": [f"unknown endpoint {path}"]}, 404)
                return
            try:
                length = int(self.headers.get("Content-Length") or 0)
                if length < 0:
                    raise ValueError("bad Content-Length")
                if length > routes.BODY_LIMIT.get(path, MAX_BODY):
                    raise ValueError("request too large")
                body = json.loads(self.rfile.read(length) or b"{}")
                if not isinstance(body, dict):
                    raise ValueError("the request body must be a JSON object")
                self._json(handler(app, body))
            except ERRORS as e:
                self._json({"ok": False, "errors": [str(e)]}, 400)
            except Exception as e:
                self._json({"ok": False, "errors": [f"unexpected error: {e}"]}, 500)

    return Handler


def make_server(root: Path, port: int) -> tuple[ThreadingHTTPServer, App]:
    for name in PAGE_MODULES:
        importlib.import_module(f".{name}", __package__)
    app = App(root=root, port=port, jobs=Jobs(root / ".logs"))
    httpd = ThreadingHTTPServer(("127.0.0.1", port), make_handler(app))
    httpd.daemon_threads = True
    app.port = httpd.server_address[1]  # port 0 (tests) picks a free one
    return httpd, app


def idle_too_long(app: App) -> bool:
    """Quiet for 30 min with no job running (a render can outlive the window that started it)."""
    return time.monotonic() - app.last_seen > IDLE_SHUTDOWN_S and not app.jobs.running()


def serve(root: Path, port: int) -> None:
    workspace.ensure(root)
    from .context import ensure_agents_md

    try:
        ensure_agents_md(root)  # agents launched from the window start in the workspace and read it
    except OSError as e:
        print(f"reelcut: could not write AGENTS.md: {e}", file=sys.stderr)
    httpd, app = make_server(root, port)
    probecache.persist(root / ".cache/probe.json")

    def warm() -> None:  # probe new media now, so the Media list is ready when it is first opened
        try:
            from .api_media import list_media
            list_media(app, {})
        except Exception as e:  # noqa: BLE001 - only a head start
            print(f"reelcut: could not read the media folder ahead of time: {e}", file=sys.stderr)

    threading.Thread(target=warm, daemon=True).start()

    def watchdog() -> None:
        while True:
            time.sleep(60)
            if idle_too_long(app):
                httpd.shutdown()
                return

    threading.Thread(target=watchdog, daemon=True).start()
    print(f"Reel Studio on http://127.0.0.1:{app.port}/ (workspace {root})", flush=True)
    try:
        httpd.serve_forever()
    finally:
        httpd.server_close()
