"""Posting the way the old Reelcut did: straight to Instagram with an access token, no service in between.

Now: Instagram's Graph API (a resumable upload, then publish). Later: Instagram can only publish
right away, so the video goes to Reelcut's own small scheduler backend (Convex, scheduler/ in the old
repository), which has Instagram fetch and publish it at the time picked. Nothing here has to be
running then.

Instagram only: Facebook and YouTube are not ported.
"""

from __future__ import annotations

import datetime as dt
import json
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Callable
from pathlib import Path
from typing import Any

from .postiz import urlopen_transport
from .settings import DirectSettings, InstagramAccount

TIMEOUT_S = 30.0
UPLOAD_TIMEOUT_S = 600.0
POLL_S = 3.0
POLL_TRIES = 200  # ten minutes at the usual pace
REFRESH_AFTER_DAYS = 7  # a long-lived token lasts 60 days and can be renewed once a day old
MAX_AHEAD = dt.timedelta(days=75)  # as far ahead as the scheduler takes a post
PLATFORMS = ("instagram",)
OLD_CONFIG = Path("~/.config/reelcut")
Transport = Callable[[urllib.request.Request, float], bytes]


class DirectError(ValueError):
    pass


def _send(req: urllib.request.Request, timeout: float, transport: Transport | None, who: str) -> Any:
    req.add_header("User-Agent", "ReelStudio/0.1")
    try:
        raw = (transport or urlopen_transport)(req, timeout)
    except urllib.error.HTTPError as e:
        body = e.read().decode(errors="replace")
        raise DirectError(_reason(body) or f"{who} answered {e.code}") from None
    except urllib.error.URLError as e:
        raise DirectError(f"can't reach {who}: {e.reason}") from None
    except TimeoutError:
        raise DirectError(f"{who} didn't answer within {timeout:g} s") from None
    try:
        return json.loads(raw) if raw else {}
    except json.JSONDecodeError:
        raise DirectError(f"{who} sent something that isn't JSON: {raw[:200]!r}") from None


def _reason(body: str) -> str:
    """The words of a Graph API or scheduler error, without the token if it was echoed back."""
    try:
        data = json.loads(body)
    except json.JSONDecodeError:
        return body.strip()[:300]
    if not isinstance(data, dict):
        return ""
    error = data.get("error")
    if isinstance(error, dict):
        return str(error.get("error_user_msg") or error.get("message") or "")[:300]
    debug = data.get("debug_info")  # the upload host's own shape
    if isinstance(debug, dict) and debug.get("message"):
        return str(debug["message"])[:300]
    return str(data.get("errorData") or data.get("errorMessage") or "")[:300]


def api_base(token: str) -> str:
    # New Meta apps issue Facebook Graph tokens (EAA...) even when signing in with Instagram.
    return "https://graph.facebook.com/v26.0" if token.startswith("EAA") else "https://graph.instagram.com"


class Instagram:
    def __init__(self, account: InstagramAccount, transport: Transport | None = None,
                 sleep: Callable[[float], None] = time.sleep) -> None:
        self.account = account
        self.transport = transport
        self.sleep = sleep

    def _get(self, path: str, **query: str) -> Any:
        query.setdefault("access_token", self.account.token)
        url = f"{api_base(self.account.token)}{path}?{urllib.parse.urlencode(query)}"
        return _send(urllib.request.Request(url, method="GET"), TIMEOUT_S, self.transport, "Instagram")

    def _post(self, path: str, **form: str) -> Any:
        body = urllib.parse.urlencode({**form, "access_token": self.account.token}, quote_via=urllib.parse.quote).encode()
        req = urllib.request.Request(api_base(self.account.token) + path, data=body, method="POST")
        req.add_header("Content-Type", "application/x-www-form-urlencoded")
        return _send(req, TIMEOUT_S, self.transport, "Instagram")

    def publish(self, video: Path, caption: str, progress: Callable[[str], None] | None = None) -> str:
        """Posts the reel now. Returns its link ("" when Instagram doesn't say)."""
        say = progress or (lambda text: None)
        me = self.account.user_id
        if not self.account.token or not me:
            raise DirectError("Connect your Instagram account first (Schedule → Settings)")
        say("Starting the reel on Instagram")
        made = self._post(f"/{me}/media", media_type="REELS", upload_type="resumable", caption=caption)
        container, uri = str(made.get("id") or ""), str(made.get("uri") or "")
        if not container or not uri.startswith("https://"):
            raise DirectError("Instagram wouldn't start the reel: no upload address came back")
        say("Uploading the video")
        data = video.read_bytes()
        req = urllib.request.Request(uri, data=data, method="POST")
        req.add_header("Authorization", f"OAuth {self.account.token}")
        req.add_header("offset", "0")
        req.add_header("file_size", str(len(data)))
        req.add_header("Content-Type", "application/octet-stream")
        try:
            sent = _send(req, UPLOAD_TIMEOUT_S, self.transport, "Instagram's upload host")
        except DirectError as e:
            raise DirectError(f"The upload didn't go through: {e}") from None
        if sent.get("success") is False:
            raise DirectError("The upload didn't go through: refused")
        say("Instagram is processing the video")
        for _ in range(POLL_TRIES + 1):
            state = self._get(f"/{container}", fields="status_code,status")
            code = str(state.get("status_code") or "")
            if code == "FINISHED":
                break
            if code in ("ERROR", "EXPIRED"):
                raise DirectError(f"Instagram couldn't use the video: {state.get('status') or code}")
            self.sleep(POLL_S)
        else:
            raise DirectError("Instagram is taking too long to process the video")
        say("Publishing")
        media = str(self._post(f"/{me}/media_publish", creation_id=container).get("id") or "")
        if not media:
            raise DirectError("Instagram didn't publish it: no post came back")
        try:
            return str(self._get(f"/{media}", fields="permalink").get("permalink") or "")
        except DirectError:
            return ""  # it is posted; only the link is missing


def connect(token: str, transport: Transport | None = None, now: dt.datetime | None = None) -> InstagramAccount:
    """Checks a pasted token with Instagram and returns the account it posts as."""
    token = token.strip()
    if not token:
        raise DirectError("Paste an Instagram access token")
    ig = Instagram(InstagramAccount(token=token), transport)
    try:
        if token.startswith("EAA"):
            data = ig._get("/me/assigned_instagram_accounts", fields="id,username")
            accounts = data.get("data") or []
            if not accounts:
                raise DirectError("this token has no Instagram account assigned. In Meta, share your Instagram account "
                                  "and allow basic access")
            if len(accounts) != 1 or (data.get("paging") or {}).get("next"):
                raise DirectError("this token covers more than one Instagram account. Generate a token sharing only "
                                  "the account you want to post as")
            user_id, username = str(accounts[0].get("id") or ""), str(accounts[0].get("username") or "")
        else:
            url = f"{api_base(token)}/me?{urllib.parse.urlencode({'fields': 'user_id,username', 'access_token': token})}"
            raw = (transport or urlopen_transport)(urllib.request.Request(url, method="GET"), TIMEOUT_S)
            # user_id is 17 digits, more than a JSON number keeps exactly in some readers: take it from the text.
            found = re.search(rb'"user_id"\s*:\s*"?(\d+)', raw)
            user_id = found.group(1).decode() if found else ""
            username = str(json.loads(raw).get("username") or "")
    except urllib.error.HTTPError as e:
        raise DirectError(f"Instagram didn't accept that token: {_reason(e.read().decode(errors='replace')) or e.code}") from None
    except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as e:
        raise DirectError(f"Instagram didn't accept that token: {e}") from None
    except DirectError as e:
        raise DirectError(f"Instagram didn't accept that token: {e}") from None
    if not user_id.isdigit() or not username:
        raise DirectError("Instagram didn't accept that token: it didn't say which account the token is for")
    return InstagramAccount(token=token, user_id=user_id, username=username,
                            issued=(now or dt.datetime.now(dt.UTC)).isoformat(timespec="seconds"))


def refreshed(account: InstagramAccount, transport: Transport | None = None,
              now: dt.datetime | None = None) -> InstagramAccount | None:
    """A renewed copy of the account when its token is old enough to renew, else None. Never raises:
    an account that can't be renewed today still posts until the token runs out."""
    now = now or dt.datetime.now(dt.UTC)
    if not account.token or account.token.startswith("EAA") or not account.issued:
        return None
    try:
        if (now - dt.datetime.fromisoformat(account.issued)).days < REFRESH_AFTER_DAYS:
            return None
        token = str(Instagram(account, transport)._get("/refresh_access_token", grant_type="ig_refresh_token").get("access_token") or "")
    except (DirectError, ValueError, TypeError):
        return None
    return account.model_copy(update={"token": token, "issued": now.isoformat(timespec="seconds")}) if token else None


class Scheduler:
    """Reelcut's scheduler backend: one Convex function per call, over its HTTP API."""

    def __init__(self, cfg: DirectSettings, transport: Transport | None = None) -> None:
        self.url, self.key = cfg.scheduler_url, cfg.scheduler_key
        self.transport = transport

    @property
    def ready(self) -> bool:
        return bool(self.url and self.key)

    def call(self, kind: str, path: str, **args: Any) -> Any:
        if not self.ready:
            raise DirectError("The scheduler isn't set up: add its address and key in Schedule → Settings")
        body = json.dumps({"path": path, "args": {**args, "secret": self.key}, "format": "json"}).encode()
        req = urllib.request.Request(f"{self.url}/api/{kind}", data=body, method="POST")
        req.add_header("Content-Type", "application/json")
        data = _send(req, TIMEOUT_S, self.transport, "the scheduler")
        if not isinstance(data, dict) or data.get("status") != "success":
            reason = (data.get("errorData") or data.get("errorMessage")) if isinstance(data, dict) else None
            raise DirectError(str(reason or "no answer from the scheduler")[:300])
        return data.get("value")

    def schedule(self, video: Path, title: str, caption: str, when: dt.datetime, account: InstagramAccount,
                 progress: Callable[[str], None] | None = None) -> dict[str, Any]:
        say = progress or (lambda text: None)
        if not account.token or not account.user_id:
            raise DirectError("Connect your Instagram account first (Schedule → Settings)")
        say("Getting ready to upload")
        upload_url = str(self.call("mutation", "posts:uploadUrl") or "")
        if not upload_url.startswith("https://"):
            raise DirectError("The scheduler didn't answer: no upload address came back")
        say("Uploading the video")
        req = urllib.request.Request(upload_url, data=video.read_bytes(), method="POST")
        req.add_header("Content-Type", "video/mp4")
        try:
            stored = _send(req, UPLOAD_TIMEOUT_S, self.transport, "the scheduler's storage")
        except DirectError as e:
            raise DirectError(f"The upload didn't go through: {e}") from None
        storage_id = str(stored.get("storageId") or "")
        if not storage_id:
            raise DirectError("The upload didn't go through: no file id came back")
        say("Scheduling")
        post = self.call("mutation", "posts:schedule", storageId=storage_id, title=title, caption=caption,
                         publishAt=when.astimezone().timestamp() * 1000, igUserId=account.user_id,
                         username=account.username, token=account.token, apiBase=api_base(account.token))
        if not isinstance(post, dict) or not post.get("id"):
            raise DirectError("The scheduler took the video but returned no post id")
        return post

    def posts(self) -> list[dict[str, Any]]:
        value = self.call("query", "posts:list")
        return [p for p in value if isinstance(p, dict)] if isinstance(value, list) else []

    def remove(self, post_id: str) -> None:
        """Cancels the post if it is still waiting and forgets it."""
        try:
            self.call("mutation", "posts:cancel", id=post_id)  # the scheduler only forgets what is not waiting
        except DirectError as e:
            if "already" not in str(e) and "No such post" not in str(e):  # posted, failed, cancelled or gone: fine
                raise
        self.call("mutation", "posts:remove", id=post_id)


def old_reelcut(config: Path | None = None) -> dict[str, Any]:
    """What the old Reelcut has saved on this computer: its Instagram account and its scheduler."""
    folder = (config or OLD_CONFIG).expanduser()

    def read(name: str) -> dict[str, Any]:
        try:
            data = json.loads((folder / name).read_text(encoding="utf-8"))
            return data if isinstance(data, dict) else {}
        except (OSError, ValueError):
            return {}

    ig, sch = read("instagram.json"), read("scheduler.json")
    account = None
    if ig.get("token") and ig.get("userId") and ig.get("username"):
        account = InstagramAccount(token=str(ig["token"]), user_id=str(ig["userId"]), username=str(ig["username"]),
                                   issued=str(ig.get("issued") or ""))
    return {"account": account, "scheduler_url": str(sch.get("url") or "").strip().rstrip("/"),
            "scheduler_key": str(sch.get("key") or "").strip()}
