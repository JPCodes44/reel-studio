"""The window as something a program can drive: commands for the open page, and what the page shows.

The MCP server (mcp.py) posts a command here; the page (ui/bridge.js) waits on /api/ui/next, runs it
like a click or a key would, and answers on /api/ui/result with what it then shows.
"""

from __future__ import annotations

import threading
import time
from typing import Any

from . import routes
from .routes import App

POLL_S = 20.0  # how long the page's request waits for a command
ALIVE_S = POLL_S + 10.0  # a page that asked this recently is open
KEEP = 200

_cond = threading.Condition()
_commands: list[dict[str, Any]] = []
_results: dict[int, dict[str, Any]] = {}
_last_id = 0
_page_seen = float("-inf")
_state: dict[str, Any] = {}


def window_open() -> bool:
    return time.monotonic() - _page_seen < ALIVE_S


@routes.get("/api/ui/next")
def ui_next(app: App, query: dict[str, str]) -> dict[str, Any]:
    """For the page: the commands after `after`, waiting up to 20 s for one. Without `after`: where to start."""
    global _page_seen
    with _cond:
        _page_seen = time.monotonic()
        if "after" not in query:
            return {"ok": True, "commands": [], "last": _last_id}
        after = int(query["after"])
        end = time.monotonic() + POLL_S
        while True:
            found = [c for c in _commands if c["id"] > after]
            left = end - time.monotonic()
            if found or left <= 0:
                _page_seen = time.monotonic()
                return {"ok": True, "commands": found, "last": max(after, _last_id) if found else after}
            _cond.wait(left)


@routes.post("/api/ui/result")
def ui_result(app: App, body: dict[str, Any]) -> dict[str, Any]:
    """For the page: how a command went, and what the page shows now."""
    global _state
    with _cond:
        if isinstance(body.get("state"), dict):
            _state = body["state"]
        if isinstance(body.get("id"), int):
            _results[body["id"]] = {"ok": bool(body.get("ok")), "result": body.get("result"), "error": body.get("error")}
            for old in sorted(_results)[:-KEEP]:
                del _results[old]
        _cond.notify_all()
    return {"ok": True}


@routes.get("/api/ui/state")
def ui_state(app: App, query: dict[str, str]) -> dict[str, Any]:
    with _cond:
        return {"ok": True, "window_open": window_open(), "state": _state}


@routes.post("/api/ui/command")
def ui_command(app: App, body: dict[str, Any]) -> dict[str, Any]:
    """Runs one action in the open window and waits for the page's answer."""
    global _last_id
    action = body.get("action")
    if not isinstance(action, str) or not action:
        raise ValueError("action must be the name of a window action")
    args = body.get("args") or {}
    if not isinstance(args, dict):
        raise ValueError("args must be an object")
    timeout = min(max(float(body.get("timeout", 8.0)), 0.5), 60.0)
    with _cond:
        if not window_open():
            raise ValueError("No Reel Studio window is open: open the app, then try again")
        _last_id += 1
        mine = _last_id
        _commands.append({"id": mine, "action": action, "args": args})
        del _commands[:-KEEP]
        _cond.notify_all()
        end = time.monotonic() + timeout
        while mine not in _results:
            left = end - time.monotonic()
            if left <= 0:
                raise ValueError(f"The window didn't answer {action} within {timeout:g} s")
            _cond.wait(left)
        answer = _results.pop(mine)
        if not answer["ok"]:
            raise ValueError(str(answer["error"] or f"{action} failed in the window"))
        return {"ok": True, "result": answer["result"], "state": _state}
