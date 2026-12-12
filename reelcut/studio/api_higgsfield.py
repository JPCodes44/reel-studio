"""The header's meters: Higgsfield credits left of this month's allotment, and Modal spend against its monthly credit."""

from __future__ import annotations

from typing import Any

from . import higgsfield, modalusage, routes
from .routes import App
from .settings import load_settings


@routes.get("/api/higgsfield")
def get_credits(app: App, query: dict[str, str]) -> dict[str, Any]:
    return {"ok": True, **higgsfield.status(force=query.get("refresh") in ("1", "true"))}


@routes.get("/api/modal")
def get_modal(app: App, query: dict[str, str]) -> dict[str, Any]:
    return {"ok": True, **modalusage.status(load_settings(app.root).modal_limit, force=query.get("refresh") in ("1", "true"))}
