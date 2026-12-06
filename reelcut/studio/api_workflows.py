"""Workflows page API: the Roblox prompt cards, filled live, copied, or run in Claude or Codex."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from ..workflows import blockframe, engine
from . import agents, routes
from .routes import App

FOLDER = Path(engine.__file__).resolve().parent


def cards() -> dict[str, engine.Workflow]:
    return {w.id: w for w in engine.load_all(FOLDER)}


def fill(card: engine.Workflow, values: dict[str, Any]) -> str:
    if card.builder == "blockframe":
        return blockframe.build(card, values)
    if card.builder == "template":
        return engine.fill(card, values)
    raise ValueError(f"{card.id}: unknown builder {card.builder!r}")


def _request(body: dict[str, Any]) -> tuple[engine.Workflow, dict[str, Any]]:
    found = cards()
    card_id = str(body.get("id", ""))
    if card_id not in found:
        raise ValueError(f"there is no workflow {card_id!r}")
    values = body.get("values") or {}
    if not isinstance(values, dict):
        raise ValueError("values must be an object")
    return found[card_id], values


@routes.get("/api/workflows")
def list_workflows(app: App, query: dict[str, str]) -> dict[str, Any]:
    out = []
    for card in cards().values():
        data = card.as_dict()  # option texts (course file paths, prompt sentences) stay on the server
        if card.builder == "blockframe":
            fixes = blockframe.fix_options(blockframe.reader(blockframe.DEFAULT_DIR))
            for f in data["fields"]:
                if f["id"] == "fixes":
                    f["options"] = [{"id": o.id, "label": o.label} for o in fixes]
        out.append(data)
    return {"ok": True, "workflows": out, "agents": agents.available()}


@routes.post("/api/workflows/render")
def render_prompt(app: App, body: dict[str, Any]) -> dict[str, Any]:
    card, values = _request(body)
    return {"ok": True, "prompt": fill(card, values)}


@routes.post("/api/workflows/run")
def run_prompt(app: App, body: dict[str, Any]) -> dict[str, Any]:
    card, values = _request(body)
    agents.launch(app.root, str(body.get("agent", "claude")), fill(card, values))
    return {"ok": True}
