"""Results page API: the numbers, and logging a post's views from the window."""

from __future__ import annotations

from typing import Any

from . import results, routes
from .performance import append, make_entry
from .routes import App


@routes.get("/api/results")
def get_results(app: App, query: dict[str, str]) -> dict[str, Any]:
    return {"ok": True, **results.summary(app.root)}


@routes.post("/api/log")
def log_numbers(app: App, body: dict[str, Any]) -> dict[str, Any]:
    if body.get("views") in (None, ""):
        raise ValueError("views is required")
    with app.lock:
        entry = make_entry(app.root, str(body.get("slug", "")), body["views"], platform=body.get("platform") or None,
                           likes=body.get("likes") or 0, comments=body.get("comments") or 0,
                           shares=body.get("shares") or 0, date=body.get("date") or None)
        append(app.root, entry)
    return {"ok": True, "entry": entry.model_dump()}
