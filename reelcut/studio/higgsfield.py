"""Higgsfield credits left this month, for the meter in the window's header.

Uses the sign-in the old Reelcut made (~/.config/reelcut/higgsfield.json) and asks Higgsfield's MCP server for the
balance and the transactions. The month is the plan's own: it starts at the latest "Subscription Credits" grant,
whose size is the allotment, and what was spent since comes off it.

Higgsfield retires a refresh token each time it is used, so a renewal is written back to that file at once and
the file is read again before every renewal. The file is never emptied here: a refused sign-in is reported.
"""

from __future__ import annotations

import datetime as dt
import json
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Callable
from pathlib import Path
from typing import Any

from .workspace import atomic_write

AUTH = "https://clerk.higgsfield.ai"
MCP = "https://mcp.higgsfield.ai/mcp"
ACCOUNT = Path("~/.config/reelcut/higgsfield.json")
PROTOCOL = "2025-06-18"
TIMEOUT_S = 20.0
TTL_S = 120.0  # how long an answer is reused
MAX_PAGES = 30  # of 100 transactions: as far back as the month's grant is looked for

# (url, headers, body, timeout) -> (status, headers with lowercase names, body)
Transport = Callable[[str, dict[str, str], bytes, float], tuple[int, dict[str, str], bytes]]


class HiggsfieldError(ValueError):
    pass


def urlopen_transport(url: str, headers: dict[str, str], body: bytes, timeout: float) -> tuple[int, dict[str, str], bytes]:
    req = urllib.request.Request(url, data=body, headers={**headers, "User-Agent": "ReelStudio/0.1"}, method="POST")
    try:
        with urllib.request.build_opener().open(req, timeout=timeout) as r:
            return r.status, {k.lower(): v for k, v in r.headers.items()}, r.read()
    except urllib.error.HTTPError as e:
        return e.code, {k.lower(): v for k, v in e.headers.items()}, e.read()
    except urllib.error.URLError as e:
        raise HiggsfieldError(f"can't reach Higgsfield: {e.reason}") from None
    except TimeoutError:
        raise HiggsfieldError(f"Higgsfield didn't answer within {timeout:g} s") from None


# ---- the sign-in ----

def _load(path: Path) -> dict[str, Any]:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def _time(text: object) -> dt.datetime | None:
    try:
        t = dt.datetime.fromisoformat(str(text).replace("Z", "+00:00"))
    except ValueError:
        return None
    return t if t.tzinfo else t.replace(tzinfo=dt.UTC)


def _iso(t: dt.datetime) -> str:
    return t.astimezone(dt.UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def signed_in(path: Path) -> bool:
    acct = _load(path)
    return bool(acct.get("refreshToken") and acct.get("clientId"))


def access_token(path: Path, send: Transport, now: dt.datetime, renew: bool = False) -> str:
    """A token Higgsfield takes: the saved one while it lasts, else a renewed one (saved before it is returned)."""
    acct = _load(path)
    if not (acct.get("refreshToken") and acct.get("clientId")):
        raise HiggsfieldError("not signed in to Higgsfield")
    expires = _time(acct.get("accessExpires"))
    if not renew and acct.get("accessToken") and expires and now < expires:
        return str(acct["accessToken"])
    for attempt in (1, 2):
        form = {"grant_type": "refresh_token", "refresh_token": acct["refreshToken"], "client_id": acct["clientId"], "resource": MCP}
        status, _, raw = send(AUTH + "/oauth/token", {"Content-Type": "application/x-www-form-urlencoded"},
                              urllib.parse.urlencode(form).encode(), TIMEOUT_S)
        try:
            answer = json.loads(raw)
        except ValueError:
            answer = {}
        if not isinstance(answer, dict):
            answer = {}
        if answer.get("error") == "invalid_grant":
            newer = _load(path)  # another window may have renewed since this one read the file
            if attempt == 1 and newer.get("refreshToken") and newer["refreshToken"] != acct["refreshToken"]:
                acct = newer
                continue
            raise HiggsfieldError("Higgsfield signed this computer out: sign in again in Reelcut")
        if not answer.get("access_token"):
            raise HiggsfieldError(f"couldn't renew access to Higgsfield ({answer.get('error') or status})")
        try:
            lasts = int(answer.get("expires_in") or 3600)
        except (TypeError, ValueError):
            lasts = 3600
        saved = {**_load(path), "clientId": acct["clientId"], "accessToken": answer["access_token"],
                 "accessExpires": _iso(now + dt.timedelta(seconds=lasts - 60)),
                 "refreshToken": answer.get("refresh_token") or acct["refreshToken"]}
        atomic_write(path, json.dumps(saved, indent=4) + "\n", 0o600)
        return str(answer["access_token"])
    raise HiggsfieldError("couldn't renew access to Higgsfield")


# ---- the MCP server ----

def _message(raw: bytes) -> dict[str, Any]:
    """The JSON-RPC answer in a reply that is plain JSON or server-sent events."""
    try:
        plain = json.loads(raw)
        if isinstance(plain, dict):
            return plain
    except ValueError:
        pass
    last: dict[str, Any] = {}
    data = ""
    for line in [*raw.decode(errors="replace").splitlines(), ""]:
        if line.startswith("data:"):
            data += line[5:].strip()
        elif not line.strip() and data:
            try:
                msg = json.loads(data)
                if isinstance(msg, dict) and ("result" in msg or "error" in msg):
                    last = msg
            except ValueError:
                pass
            data = ""
    return last


class _Client:
    """One conversation with the MCP server: initialize, then tool calls."""

    def __init__(self, path: Path, send: Transport, now: dt.datetime):
        self.path, self.send, self.now = path, send, now
        self.token = access_token(path, send, now)
        self.session = ""
        self.next_id = 1
        self._open()

    def _post(self, message: dict[str, Any]) -> tuple[int, dict[str, str], bytes]:
        headers = {"Content-Type": "application/json", "Accept": "application/json, text/event-stream",
                   "Authorization": f"Bearer {self.token}", "MCP-Protocol-Version": PROTOCOL}
        if self.session:
            headers["Mcp-Session-Id"] = self.session
        return self.send(MCP, headers, json.dumps(message).encode(), TIMEOUT_S)

    def _rpc(self, method: str, params: dict[str, Any]) -> tuple[int, dict[str, str], dict[str, Any]]:
        self.next_id += 1
        status, headers, raw = self._post({"jsonrpc": "2.0", "id": self.next_id, "method": method, "params": params})
        return status, headers, _message(raw)

    def _open(self) -> None:
        init = {"protocolVersion": PROTOCOL, "capabilities": {}, "clientInfo": {"name": "reel-studio", "version": "0.1"}}
        status, headers, msg = self._rpc("initialize", init)
        if status == 401:  # a token that looked good and wasn't: renew once
            self.token = access_token(self.path, self.send, self.now, renew=True)
            status, headers, msg = self._rpc("initialize", init)
        if status == 401:
            raise HiggsfieldError("Higgsfield didn't accept the sign-in: sign in again in Reelcut")
        if "result" not in msg:
            raise HiggsfieldError(f"couldn't reach Higgsfield ({status})")
        self.session = headers.get("mcp-session-id", "")
        self._post({"jsonrpc": "2.0", "method": "notifications/initialized"})

    def call(self, tool: str, args: dict[str, Any]) -> dict[str, Any]:
        status, _, msg = self._rpc("tools/call", {"name": tool, "arguments": args})
        result = msg.get("result")
        if not isinstance(result, dict) or result.get("isError"):
            error = msg.get("error")
            words = error.get("message") if isinstance(error, dict) else ""
            raise HiggsfieldError(f"Higgsfield's {tool} failed" + (f": {words}" if words else f" ({status})"))
        if isinstance(result.get("structuredContent"), dict) and result["structuredContent"]:
            return result["structuredContent"]
        for block in result.get("content") or []:
            try:
                data = json.loads(block.get("text", "")) if isinstance(block, dict) else None
            except ValueError:
                continue
            if isinstance(data, dict):
                return data
        raise HiggsfieldError(f"Higgsfield's {tool} sent nothing")


# ---- the month ----

def _credits(t: dict[str, Any]) -> float:
    try:
        return float(t.get("credits") or 0)
    except (TypeError, ValueError):
        return 0.0


def _is_grant(t: dict[str, Any]) -> bool:
    """The plan's monthly credits arriving (not a top-up, and not the "Reset" that takes the unused ones away)."""
    return t.get("action") == "grant" and "subscription" in str(t.get("display_name", "")).lower() and _credits(t) > 0


def _next_month(t: dt.datetime) -> dt.datetime:
    year, month = (t.year + 1, 1) if t.month == 12 else (t.year, t.month + 1)
    for day in range(t.day, 27, -1):  # the 31st becomes the 30th, or the 28th
        try:
            return t.replace(year=year, month=month, day=day)
        except ValueError:
            continue
    return t.replace(year=year, month=month)


def month(balance: float, transactions: list[dict[str, Any]], plan: str = "") -> dict[str, Any]:
    """This month's credits from the transactions, newest first: the allotment, what was spent of it, what is left.

    Charges and their refunds count as spending; top-ups and expiring credits don't. With no grant among the
    transactions there is no allotment to measure against, and only the balance is known.
    """
    spent = 0.0
    grant = None
    for t in transactions:
        if _is_grant(t):
            grant = t
            break
        if t.get("action") in ("spend", "refund"):
            spent -= _credits(t)  # a charge is negative, its refund positive
    out: dict[str, Any] = {"plan": plan, "balance": round(balance, 2), "allotment": None, "spent": None, "left": None,
                           "fraction_left": None, "granted": None, "resets": None}
    if grant is None:
        return out
    allotment = _credits(grant)
    spent = max(0.0, spent)
    left = min(allotment, max(0.0, allotment - spent))
    granted = _time(grant.get("created_at"))
    out.update(allotment=round(allotment, 2), spent=round(spent, 2), left=round(left, 2), fraction_left=round(left / allotment, 4),
               granted=_iso(granted) if granted else None, resets=_iso(_next_month(granted)) if granted else None)
    return out


def fetch(path: Path, send: Transport, now: dt.datetime) -> dict[str, Any]:
    client = _Client(path, send, now)
    balance = client.call("balance", {})
    items: list[dict[str, Any]] = []
    cursor = 0
    for _ in range(MAX_PAGES):
        page = client.call("transactions", {"size": 100, **({"cursor": cursor} if cursor else {})})
        got = [t for t in page.get("items") or [] if isinstance(t, dict)]
        items += got
        nxt = page.get("next_cursor")
        if any(_is_grant(t) for t in got) or not got or not isinstance(nxt, int) or nxt <= 0:
            break
        cursor = nxt
    return month(_credits({"credits": balance.get("credits")}), items, str(balance.get("subscription_plan_type") or ""))


_lock = threading.Lock()
_cache: dict[str, Any] = {"at": 0.0, "data": None, "path": None}


def status(force: bool = False, send: Transport | None = None) -> dict[str, Any]:
    """What the header shows. Never raises: a problem comes back as `error`, beside the last good numbers if any."""
    path = ACCOUNT.expanduser()
    with _lock:
        if _cache["path"] != path:
            _cache.update(at=0.0, data=None, path=path)
        if not signed_in(path):
            return {"connected": False}
        if not force and _cache["data"] is not None and time.monotonic() - _cache["at"] < TTL_S:
            return _cache["data"]
        now = dt.datetime.now(dt.UTC)
        try:
            data = {"connected": True, **fetch(path, send or urlopen_transport, now), "updated": _iso(now)}
        except HiggsfieldError as e:
            data = {"connected": True, **{k: v for k, v in (_cache["data"] or {}).items() if k not in ("connected", "error")}, "error": str(e)}
        _cache.update(at=time.monotonic(), data=data)
        return data
