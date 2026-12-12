"""Trending reel formats from MakeViral's public template list, as reference reels for a storyboard.

Only the free, keyless read (GET /api/v1/templates) is used: a name, a summary, a rank (1 = the most used format of
the last two weeks) and an example video with its poster. Nothing here signs in, runs a template or spends credits.
The videos are played from MakeViral's own addresses; nothing is copied.
"""

from __future__ import annotations

import json
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Callable
from typing import Any

API = "https://www.makeviral.ai/api/v1/templates"
TIMEOUT_S = 12.0
TTL_S = 900.0  # how long an answer is reused
MAX_LIMIT = 50  # the most the API gives in one answer; it has no second page
MAX_QUERY = 200
MAX_CACHED = 64  # searches remembered

# (url, timeout) -> (status, headers with lowercase names, body)
Transport = Callable[[str, float], tuple[int, dict[str, str], bytes]]


class MakeViralError(ValueError):
    pass


def urlopen_transport(url: str, timeout: float) -> tuple[int, dict[str, str], bytes]:
    req = urllib.request.Request(url, headers={"Accept": "application/json", "User-Agent": "ReelStudio"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.status, {k.lower(): v for k, v in r.headers.items()}, r.read(4 << 20)
    except urllib.error.HTTPError as e:
        return e.code, {k.lower(): v for k, v in e.headers.items()}, e.read(1 << 16)
    except (OSError, ValueError) as e:
        raise MakeViralError(f"MakeViral can't be reached: {getattr(e, 'reason', e)}") from e


def _https(value: object) -> str:
    """An https address, or nothing: these go into the page as a video's and a picture's source."""
    return value if isinstance(value, str) and value.startswith("https://") and len(value) <= 2000 else ""


def _trend(t: object) -> dict[str, Any] | None:
    if not isinstance(t, dict):
        return None
    example = t.get("example") if isinstance(t.get("example"), dict) else {}
    original = example.get("originalReel") if isinstance(example.get("originalReel"), dict) else {}
    video = _https(example.get("video"))
    if not (isinstance(t.get("slug"), str) and isinstance(t.get("name"), str) and video):
        return None  # without a video there is nothing to watch
    seconds, rank = example.get("seconds"), t.get("rank")
    return {"slug": t["slug"], "name": t["name"][:120], "summary": str(t.get("summary") or "")[:600],
            "rank": rank if isinstance(rank, int) and not isinstance(rank, bool) else None,
            "video": video, "poster": _https(example.get("poster")),
            "seconds": round(float(seconds), 1) if isinstance(seconds, (int, float)) and not isinstance(seconds, bool) else None,
            "page": _https(t.get("pageUrl")), "creator": str(original.get("creator") or "")[:80],
            "original": _https(original.get("url"))}


def fetch(query: str, send: Transport) -> list[dict[str, Any]]:
    """Everything the API gives for a search, in one request: it has no second page, so a longer list is the same
    question asked again. Asking once for the most and handing it out in slices costs one request per search."""
    params = {"output": "video", "limit": str(MAX_LIMIT), **({"query": query} if query else {})}
    status, headers, body = send(f"{API}?{urllib.parse.urlencode(params)}", TIMEOUT_S)
    if status == 429:
        wait = headers.get("retry-after", "")
        raise MakeViralError(f"MakeViral is asking for a pause{f' of {wait} s' if wait.isdigit() else ''}: try again a little later")
    if status != 200:
        raise MakeViralError(f"MakeViral answered {status}")
    try:
        items = json.loads(body)["templates"]
        if not isinstance(items, list):
            raise TypeError("templates is not a list")
    except (ValueError, KeyError, TypeError) as e:
        raise MakeViralError(f"MakeViral's answer could not be read: {e}") from e
    return [t for t in map(_trend, items) if t]


_lock = threading.Lock()
_cache: dict[str, tuple[float, list[dict[str, Any]]]] = {}


def trends(query: object = "", limit: object = 20, send: Transport | None = None) -> dict[str, Any]:
    """The formats matching `query` (none: the most used first). Never raises for a network problem: that comes back
    as `error`, beside the last good answer to the same question if there is one (`stale`)."""
    query = " ".join(str(query or "").split())[:MAX_QUERY]
    try:
        limit = min(MAX_LIMIT, max(1, int(limit)))  # type: ignore[call-overload]
    except (TypeError, ValueError):
        limit = 20
    key = query.lower()
    with _lock:
        hit = _cache.get(key)
    if hit and time.monotonic() - hit[0] < TTL_S:
        return {"trends": hit[1][:limit], "more": len(hit[1]) > limit}
    try:
        found = fetch(query, send or urlopen_transport)
    except MakeViralError as e:
        return {"trends": hit[1][:limit] if hit else [], "more": bool(hit) and len(hit[1]) > limit, "error": str(e), "stale": bool(hit)}
    with _lock:
        if len(_cache) >= MAX_CACHED:
            _cache.pop(min(_cache, key=lambda k: _cache[k][0]))
        _cache[key] = (time.monotonic(), found)
    return {"trends": found[:limit], "more": len(found) > limit}
