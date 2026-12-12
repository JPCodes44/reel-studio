import io
import json
import shutil
import threading
import time

import pytest

from reelcut.studio import mcp, routes
from reelcut.studio.spec import load_spec

SPEC = {"title": "Demo", "platform": "instagram",
        "clips": [{"file": "landscape.mp4", "end": 2.0}, {"file": "portrait.mp4", "end": 2.0}],
        "post": {"caption": "Hello", "hashtags": ["#demo"]}}


@pytest.fixture
def server(studio, client, media):
    shutil.copy(media["landscape"], studio / "media/landscape.mp4")
    shutil.copy(media["portrait"], studio / "media/portrait.mp4")
    (studio / "reels/demo").mkdir(parents=True)
    (studio / "reels/demo/spec.json").write_text(json.dumps(SPEC))
    return mcp.Server(client.app.port)


def call(server, name, **args):
    reply = server.handle({"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": name, "arguments": args}})
    result = reply["result"]
    first = result["content"][0]
    return result["isError"], json.loads(first["text"]) if first["type"] == "text" and first["text"][:1] in "{[" else first


def test_every_route_is_a_tool(client):
    """Nothing the window can ask of the server is out of an agent's reach."""
    covered = {(r.method, r.path) for r in mcp.ROUTES}
    every = {("GET", p) for p in routes.GET} | {("POST", p) for p in routes.POST}
    missing = {(m, p) for m, p in every if p not in mcp.INTERNAL} - covered
    assert not missing, f"add these routes to mcp.ROUTES (or INTERNAL): {sorted(missing)}"
    assert not covered - every, f"mcp.ROUTES names routes that don't exist: {sorted(covered - every)}"
    names = [t["name"] for t in mcp.Server(client.app.port).tools()]
    assert len(names) == len(set(names))


def test_every_command_is_a_tool():
    tools = mcp.cli_tools()
    assert {"cli_new", "cli_frame", "cli_lint", "cli_render", "cli_schedule_add", "cli_schedule_remove", "cli_post",
            "cli_probe", "cli_context"} <= set(tools)
    assert "cli_app" not in tools and "cli_mcp" not in tools
    add = tools["cli_schedule_add"]
    assert add["schema"]["required"] == ["slug"]
    assert add["schema"]["properties"]["platforms"]["type"] == "array"
    argv = mcp.cli_argv(add, {"slug": "demo", "when": "2030-01-01T10:00", "platforms": ["instagram", "tiktok"], "manual": True})
    assert argv == ["schedule", "add", "--platform", "instagram", "--platform", "tiktok", "--manual", "--", "demo", "2030-01-01T10:00"]


def test_protocol(server):
    init = server.handle({"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2025-03-26"}})
    assert init["result"]["protocolVersion"] == "2025-03-26" and init["result"]["serverInfo"]["name"] == "reel-studio"
    assert server.handle({"jsonrpc": "2.0", "method": "notifications/initialized"}) is None
    tools = server.handle({"jsonrpc": "2.0", "id": 2, "method": "tools/list"})["result"]["tools"]
    assert all(t["inputSchema"]["type"] == "object" and t["description"] for t in tools)
    assert server.handle({"jsonrpc": "2.0", "id": 3, "method": "nope"})["error"]["code"] == -32601


def test_stdio_round_trip(server, monkeypatch):
    monkeypatch.setattr(mcp, "Server", lambda port: server)
    out = io.StringIO()
    lines = [{"jsonrpc": "2.0", "id": 1, "method": "ping"}, "not json",
             {"jsonrpc": "2.0", "id": 2, "method": "tools/call", "params": {"name": "reels_list", "arguments": {}}}]
    mcp.serve(0, io.StringIO("\n".join(x if isinstance(x, str) else json.dumps(x) for x in lines) + "\n"), out)
    replies = [json.loads(x) for x in out.getvalue().splitlines()]
    assert {r.get("id") for r in replies} == {1, None, 2}
    assert json.loads(next(r for r in replies if r.get("id") == 2)["result"]["content"][0]["text"])["reels"][0]["slug"] == "demo"


def test_reel_tools(server, studio):
    err, data = call(server, "reel_get", slug="demo")
    assert not err and data["spec"]["title"] == "Demo"
    assert not call(server, "reel_clips", slug="demo", op="remove", index=0)[0]
    assert not call(server, "reel_patch", slug="demo", path="title", value="Renamed")[0]
    spec = load_spec(studio / "reels/demo/spec.json")
    assert spec.title == "Renamed" and [c.file for c in spec.clips] == ["portrait.mp4"]
    err, data = call(server, "reel_set_spec", slug="demo", spec={**SPEC, "title": "Whole"})
    assert not err and load_spec(studio / "reels/demo/spec.json").title == "Whole"
    assert call(server, "reel_set_spec", slug="fresh", spec=SPEC)[0]  # no such reel without create
    assert not call(server, "reel_set_spec", slug="fresh", spec=SPEC, create=True)[0]
    assert (studio / "reels/fresh/spec.json").is_file()
    err, data = call(server, "reel_get", slug="nope")
    assert err and "no reel named" in data["text"]
    assert call(server, "reel_get")[0]  # missing slug


def test_media_tools(server, studio):
    err, data = call(server, "media_list", filter="land")
    assert not err and [f["rel"] for f in data["files"]] == ["landscape.mp4"] and "sidebar" not in data
    err, data = call(server, "media_file_path", rel="landscape.mp4")
    assert not err and data["path"] == str(studio / "media/landscape.mp4")
    err, pic = call(server, "media_thumbnail", rel="landscape.mp4")
    assert not err and pic["type"] == "image" and pic["mimeType"] == "image/jpeg"


def test_job_tools_wait(server):
    err, data = call(server, "media_silences", rel="landscape.mp4", wait_seconds=30)
    assert not err and data["job"]["status"] == "done"
    err, job = call(server, "job_wait", id=data["job"]["id"], timeout=5)
    assert not err and job["status"] == "done"


def test_cli_tool_runs(server):
    err, data = call(server, "cli_lint", slug="demo", json=True)
    assert not err and "issues" in json.dumps(data)
    err, data = call(server, "cli_lint", slug="nope")
    assert err


def test_window_tools_need_a_window_and_reach_it(server, client):
    from reelcut.studio import api_ui

    api_ui._page_seen = float("-inf")
    err, data = call(server, "ui_navigate", view="schedule")
    assert err and "No Reel Studio window is open" in data["text"]

    def page():  # what ui/bridge.js does
        _, j = client.get("/api/ui/next")
        _, j = client.get(f"/api/ui/next?after={j['last']}")
        for cmd in j["commands"]:
            client.post("/api/ui/result", {"id": cmd["id"], "ok": True, "result": {"got": cmd},
                                           "state": {"view": cmd["args"]["view"]}})

    t = threading.Thread(target=page)
    t.start()
    for _ in range(100):
        if api_ui.window_open():
            break
        time.sleep(0.02)
    err, data = call(server, "ui_navigate", view="schedule")
    t.join()
    assert not err and data["result"]["got"]["action"] == "navigate" and data["state"] == {"view": "schedule"}
    err, data = call(server, "ui_state")
    assert not err and data["window_open"] and data["state"] == {"view": "schedule"}


def test_starts_its_own_server_when_none_runs(studio):
    import socket

    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        free = s.getsockname()[1]
    server = mcp.Server(free)
    err, data = call(server, "ping")
    assert not err and data == {"ok": True}
    server.backend._own.shutdown()
    server.backend._own.server_close()
