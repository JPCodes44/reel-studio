"""Creators whose reels a storyboard can take as its reference reel: a saved list of Instagram user names, and each
one's recent reels, read with Instagram's Business Discovery (the official way to read another professional account).

The lookup needs a Facebook-login token with instagram_basic, instagram_manage_insights and pages_read_engagement,
for an Instagram professional account linked to a Facebook Page. It is kept apart from the posting token, in
~/.config/reelcut/instagram-discovery.json: {"token": ..., "accounts": [{"id": ..., "username": ...}]}. The token
never leaves the server. Only professional accounts can be read, and Instagram gives no video address for some
reels (licensed music): those still have a picture and their link.
"""

from __future__ import annotations

import json
import re
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Callable
from pathlib import Path
from typing import Any

from .workspace import WorkspaceError, atomic_write

ACCOUNT = Path("~/.config/reelcut/instagram-discovery.json")
GRAPH = "https://graph.facebook.com/v27.0"
TIMEOUT_S = 20.0
TTL_S = 1800.0  # how long a creator's reels are reused: Instagram allows about 200 lookups an hour
PAGE = 24  # posts asked for at a time (not all of them are reels)
MAX_CREATORS = 60
MAX_CACHED = 120
USERNAME = re.compile(r"[a-z0-9._]{1,30}")
FIELDS = ("business_discovery.username(%s){username,name,followers_count,media.limit(%d)%s{id,media_type,"
          "media_product_type,permalink,like_count,comments_count,view_count,media_url,thumbnail_url,timestamp,caption}}")

# (url, timeout) -> (status, body)
Transport = Callable[[str, float], tuple[int, bytes]]


class CreatorsError(ValueError):
    pass


def urlopen_transport(url: str, timeout: float) -> tuple[int, bytes]:
    req = urllib.request.Request(url, headers={"Accept": "application/json", "User-Agent": "ReelStudio"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.status, r.read(8 << 20)
    except urllib.error.HTTPError as e:
        return e.code, e.read(1 << 16)
    except (OSError, ValueError) as e:
        reason = str(getattr(e, "reason", e))
        raise CreatorsError(f"Instagram can't be reached: {reason.split('access_token')[0]}") from None


def account() -> dict[str, str] | None:
    """The token and the Instagram account lookups are made as, or None when creator lookup isn't set up."""
    try:
        data = json.loads(ACCOUNT.expanduser().read_text(encoding="utf-8"))
        first = data["accounts"][0]
        token, uid = data["token"], first["id"]
    except (OSError, ValueError, KeyError, IndexError, TypeError):
        return None
    if not (isinstance(token, str) and token and isinstance(uid, str) and uid.isdigit()):
        return None
    return {"token": token, "id": uid, "username": str(first.get("username") or "")}


def clean(name: object) -> str:
    """A user name as Instagram spells it, from what a person types: @name, a profile link, or the bare name."""
    text = str(name or "").strip()
    m = re.match(r"(?:https?://)?(?:www\.)?instagram\.com/([^/?#\s]+)", text, re.I)
    text = (m.group(1) if m else text).lstrip("@").lower()
    if not USERNAME.fullmatch(text) or text in ("reel", "reels", "p", "explore", "stories"):
        raise WorkspaceError("that is not an Instagram user name")
    return text


def _file(root: Path) -> Path:
    return root / "creators.json"


def saved(root: Path) -> list[str]:
    try:
        names = json.loads(_file(root).read_text(encoding="utf-8"))["creators"]
    except (OSError, ValueError, KeyError, TypeError):
        return []
    return [n for n in names if isinstance(n, str) and USERNAME.fullmatch(n)][:MAX_CREATORS] if isinstance(names, list) else []


def _save(root: Path, names: list[str]) -> list[str]:
    atomic_write(_file(root), json.dumps({"creators": names}, indent=2) + "\n")
    return names


def add(root: Path, name: object) -> list[str]:
    name, names = clean(name), saved(root)
    if name in names:
        return names
    if len(names) >= MAX_CREATORS:
        raise WorkspaceError(f"the list holds at most {MAX_CREATORS} creators")
    return _save(root, [*names, name])


def remove(root: Path, name: object) -> list[str]:
    name = clean(name)
    return _save(root, [n for n in saved(root) if n != name])


def _https(value: object) -> str:
    return value if isinstance(value, str) and value.startswith("https://") and len(value) <= 4000 else ""


def _count(value: object) -> int | None:
    return value if isinstance(value, int) and not isinstance(value, bool) and value >= 0 else None


def _reel(m: object) -> dict[str, Any] | None:
    if not isinstance(m, dict) or not (m.get("media_product_type") == "REELS" or m.get("media_type") == "VIDEO"):
        return None
    link = _https(m.get("permalink"))
    if not link or not isinstance(m.get("id"), str):
        return None
    return {"id": m["id"], "url": link, "video": _https(m.get("media_url")), "poster": _https(m.get("thumbnail_url")),
            "caption": str(m.get("caption") or "")[:600], "views": _count(m.get("view_count")),
            "likes": _count(m.get("like_count")), "comments": _count(m.get("comments_count")),
            "posted": str(m.get("timestamp") or "")[:32]}


def fetch(acct: dict[str, str], name: str, after: str, send: Transport) -> dict[str, Any]:
    cursor = f".after({after})" if after else ""
    query = urllib.parse.urlencode({"fields": FIELDS % (name, PAGE, cursor), "access_token": acct["token"]})
    status, body = send(f"{GRAPH}/{acct['id']}?{query}", TIMEOUT_S)
    try:
        data = json.loads(body)
        if not isinstance(data, dict):
            raise TypeError("not an object")
    except (ValueError, TypeError):
        raise CreatorsError(f"Instagram answered {status} with something that isn't JSON") from None
    error = data.get("error")
    if status != 200 or isinstance(error, dict):
        error = error if isinstance(error, dict) else {}
        if error.get("error_subcode") == 2207013:
            raise CreatorsError(f"@{name} can't be read: there is no such account, or it is a personal one "
                                "(only business and creator accounts can be looked up)")
        if error.get("code") in (4, 17, 32, 613, 80002):
            raise CreatorsError("Instagram is asking for a pause (too many lookups this hour): try again later")
        if error.get("code") == 190:
            raise CreatorsError("the creator-lookup token has expired: it needs to be made again")
        words = str(error.get("error_user_msg") or error.get("message") or f"Instagram answered {status}")
        raise CreatorsError(words.replace(acct["token"], "…")[:300])
    found = data.get("business_discovery")
    if not isinstance(found, dict):
        raise CreatorsError(f"Instagram gave nothing for @{name}")
    media = found.get("media") if isinstance(found.get("media"), dict) else {}
    items = media.get("data") if isinstance(media.get("data"), list) else []
    cursors = media.get("paging", {}).get("cursors", {}) if isinstance(media.get("paging"), dict) else {}
    nxt = cursors.get("after") if isinstance(cursors, dict) else None
    return {"creator": {"username": str(found.get("username") or name), "name": str(found.get("name") or "")[:120],
                        "followers": _count(found.get("followers_count"))},
            "reels": [r for r in map(_reel, items) if r],
            "after": nxt if isinstance(nxt, str) and re.fullmatch(r"[A-Za-z0-9_\-=]{1,600}", nxt) and len(items) >= PAGE else ""}


_lock = threading.Lock()
_cache: dict[tuple[str, str, str], tuple[float, dict[str, Any]]] = {}


def reels(name: object, after: object = "", fresh: bool = False, send: Transport | None = None) -> dict[str, Any]:
    """A creator's recent reels, newest first, a page at a time (`after` is the last answer's). Never raises for a
    problem reaching Instagram: that comes back as `error`, beside the last good answer if there is one (`stale`)."""
    name = clean(name)
    after = str(after or "")
    if after and not re.fullmatch(r"[A-Za-z0-9_\-=]{1,600}", after):
        raise WorkspaceError("after must be the cursor of an earlier answer")
    acct = account()
    if acct is None:
        return {"connected": False, "creator": {"username": name, "name": "", "followers": None}, "reels": [], "after": ""}
    key = (acct["id"], name, after)
    with _lock:
        hit = _cache.get(key)
    if hit and not fresh and time.monotonic() - hit[0] < TTL_S:
        return {"connected": True, **hit[1]}
    try:
        found = fetch(acct, name, after, send or urlopen_transport)
    except CreatorsError as e:
        empty = {"creator": {"username": name, "name": "", "followers": None}, "reels": [], "after": ""}
        return {"connected": True, **(hit[1] if hit else empty), "error": str(e), "stale": bool(hit)}
    with _lock:
        if len(_cache) >= MAX_CACHED:
            _cache.pop(min(_cache, key=lambda k: _cache[k][0]))
        _cache[key] = (time.monotonic(), found)
    return {"connected": True, **found}
