"""Postiz public-API client for video reels (stdlib only). Docs: https://docs.postiz.com/public-api

Flow: upload the MP4 once (POST /upload, multipart), then create one post (POST /posts) with one item
per platform: value[0].image = [the upload] plus that platform's settings. An optional first comment
rides along as value[1]. The transport is injectable, so tests use recorded responses and never
reach the network.
"""

from __future__ import annotations

import datetime as dt
import json
import secrets
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Callable
from pathlib import Path
from typing import Any

from .settings import PostizSettings

TIMEOUT_S = 60
UPLOAD_TIMEOUT_S = 600
MAX_UPLOAD = 1 << 30  # 1 GB
PLATFORM_OF = {"tiktok": "tiktok", "instagram": "instagram", "instagram-standalone": "instagram",
               "youtube": "youtube", "facebook": "facebook"}
HINTS = {401: "API key rejected", 403: "not allowed for this key", 413: "upload too large",
         429: "Postiz rate limit hit, try later"}
Transport = Callable[[urllib.request.Request, float], bytes]


class PostizError(ValueError):
    def __init__(self, message: str, status: int | None = None) -> None:
        super().__init__(message)
        self.status = status  # HTTP status, None for network and parse errors


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    """urllib would copy Authorization to the redirect target, even on another host or over http."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):  # type: ignore[no-untyped-def]
        raise urllib.error.HTTPError(req.full_url, code, f"redirected to {newurl}", headers, fp)


_OPENER = urllib.request.build_opener(_NoRedirect)


def urlopen_transport(req: urllib.request.Request, timeout: float) -> bytes:
    with _OPENER.open(req, timeout=timeout) as r:
        return r.read()


class Client:
    def __init__(self, cfg: PostizSettings, transport: Transport | None = None) -> None:
        self.cfg = cfg
        self.transport = transport

    def _request(self, method: str, path: str, body: bytes | None = None, ctype: str | None = None,
                 timeout: float = TIMEOUT_S) -> Any:
        if not self.cfg.api_key:
            raise PostizError("No Postiz API key: add it in Schedule → Settings")
        req = urllib.request.Request(self.cfg.base_url + path, data=body, method=method)
        req.add_header("Authorization", self.cfg.api_key)  # the raw key, no "Bearer" (per the Postiz docs)
        req.add_header("Accept", "application/json")
        req.add_header("User-Agent", "ReelStudio/0.1")
        if ctype:
            req.add_header("Content-Type", ctype)
        transport = self.transport or urlopen_transport
        try:
            raw = transport(req, timeout)
        except urllib.error.HTTPError as e:
            if 300 <= e.code < 400:
                raise PostizError(f"Postiz redirected the request ({e.reason}); the key was not sent there. "
                                  "Check the Postiz URL in Schedule → Settings", e.code) from None
            detail = e.read().decode(errors="replace")[:400]
            hint = HINTS.get(e.code)
            raise PostizError(f"Postiz {e.code}{' ' + hint if hint else ''}: {detail}", e.code) from None
        except urllib.error.URLError as e:
            raise PostizError(f"Can't reach Postiz at {self.cfg.base_url}: {e.reason}") from None
        except TimeoutError:
            raise PostizError(f"Postiz didn't answer within {timeout:g} s") from None
        if not raw:
            return None
        try:
            return json.loads(raw)
        except json.JSONDecodeError:
            raise PostizError(f"Postiz sent something that isn't JSON: {raw[:200]!r}") from None

    def integrations(self) -> list[dict[str, Any]]:
        data = self._request("GET", "/integrations")
        if not isinstance(data, list):
            raise PostizError("unexpected /integrations response")
        return [{"id": str(i.get("id")), "name": i.get("name") or "", "identifier": i.get("identifier") or "",
                 "platform": PLATFORM_OF.get(i.get("identifier") or ""), "picture": i.get("picture"),
                 "disabled": bool(i.get("disabled"))} for i in data if isinstance(i, dict)]

    def upload(self, file: Path) -> dict[str, str]:
        if file.stat().st_size > MAX_UPLOAD:
            raise PostizError(f"{file.name} is over 1 GB; Postiz won't take it")
        boundary = "rs" + secrets.token_hex(12)
        body = b"".join([
            f"--{boundary}\r\n".encode(),
            f'Content-Disposition: form-data; name="file"; filename="{file.name}"\r\n'.encode(),
            b"Content-Type: video/mp4\r\n\r\n",
            file.read_bytes(),
            f"\r\n--{boundary}--\r\n".encode(),
        ])
        data = self._request("POST", "/upload", body, f"multipart/form-data; boundary={boundary}", UPLOAD_TIMEOUT_S)
        if not isinstance(data, dict) or "id" not in data or "path" not in data:
            raise PostizError(f"unexpected /upload response: {str(data)[:200]}")
        return {"id": str(data["id"]), "path": str(data["path"])}

    def create(self, payload: dict[str, Any]) -> list[dict[str, str]]:
        data = self._request("POST", "/posts", json.dumps(payload).encode(), "application/json")
        posts = ([{"id": str(p["postId"]), "integration": str(p.get("integration", ""))}
                  for p in data if isinstance(p, dict) and p.get("postId")] if isinstance(data, list) else [])
        if not posts:
            raise PostizError(f"Postiz accepted the request but returned no post id: {str(data)[:200]}")
        return posts

    def delete(self, post_id: str) -> None:
        try:
            self._request("DELETE", f"/posts/{urllib.parse.quote(post_id, safe='')}")
        except PostizError as e:
            if e.status != 404:  # 404 = already gone, which is what we wanted
                raise


def to_utc_iso(local_when: str) -> str:
    """'2026-12-01T07:30' in this machine's timezone → '2026-12-01T12:30:00.000Z'."""
    local = dt.datetime.fromisoformat(local_when).astimezone()
    return local.astimezone(dt.UTC).strftime("%Y-%m-%dT%H:%M:%S.000Z")


def provider_settings(platform: str, cfg: PostizSettings, title: str) -> dict[str, Any]:
    if platform == "tiktok":
        return {"__type": "tiktok", "title": title[:90], "privacy_level": cfg.tiktok_privacy, "duet": False,
                "stitch": False, "comment": True, "autoAddMusic": "no", "brand_content_toggle": False,
                "brand_organic_toggle": False, "content_posting_method": cfg.tiktok_method}
    if platform == "instagram":
        return {"__type": "instagram", "post_type": "post", "collaborators": []}  # a video post becomes a reel
    if platform == "youtube":
        return {"__type": "youtube", "title": title[:100], "type": cfg.youtube_privacy,
                "selfDeclaredMadeForKids": "no", "tags": []}
    if platform == "facebook":
        return {"__type": "facebook"}
    raise PostizError(f"unknown platform {platform!r}")


def build_post(cfg: PostizSettings, platforms: list[str], when: str, caption: str, title: str,
               media: dict[str, str], first_comment: str | None = None, now: bool = False) -> dict[str, Any]:
    value: list[dict[str, Any]] = [{"content": caption, "image": [media]}]
    if first_comment:
        value.append({"content": first_comment, "image": []})
    return {
        "type": "now" if now else "schedule",
        "date": to_utc_iso(when),
        "shortLink": False,
        "tags": [],
        "posts": [{"integration": {"id": cfg.channels[p].id}, "value": value,
                   "settings": provider_settings(p, cfg, title)} for p in platforms],
    }


def schedule_reel(client: Client, video: Path, platforms: list[str], caption: str, title: str, when: str, *,
                  first_comment: str | None = None, now: bool = False,
                  clock: Callable[[], dt.datetime] | None = None) -> list[dict[str, str]]:
    cfg = client.cfg
    if not cfg.api_key:
        raise PostizError("No Postiz API key: add it in Schedule → Settings")
    if not platforms:
        raise PostizError("Pick at least one platform")
    missing = [p for p in platforms if p not in cfg.channels]
    if missing:
        raise PostizError(f"Pick your {', '.join(missing)} channel in Schedule → Settings first")
    if not video.is_file():
        raise PostizError("Render the reel before sending it")
    current = (clock or dt.datetime.now)().replace(second=0, microsecond=0)
    if not now and dt.datetime.fromisoformat(when) <= current:
        raise PostizError("That time is in the past: pick a new time or use Post now")
    media = client.upload(video)
    at = current.isoformat(timespec="minutes") if now else when
    posts = client.create(build_post(cfg, platforms, at, caption, title, media, first_comment, now))
    by_integration = {cfg.channels[p].id: p for p in platforms}
    return [{**p, "platform": by_integration.get(p["integration"], "")} for p in posts]
