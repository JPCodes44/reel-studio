from reelcut.studio import agents
from reelcut.studio.api_workflows import cards, fill


def test_list_the_cards(client):
    status, data = client.get("/api/workflows")
    assert status == 200 and [w["id"] for w in data["workflows"]] == ["viral", "town", "blockframe"]
    blockframe = data["workflows"][2]
    fixes = next(f for f in blockframe["fields"] if f["id"] == "fixes")
    assert fixes["kind"] == "multi" and fixes["options"]  # read from the copied prompts/fixes.txt
    assert all(set(o) == {"id", "label"} for w in data["workflows"] for f in w["fields"] for o in f["options"])
    assert isinstance(data["agents"], list)


def test_render_a_prompt(client):
    status, data = client.post("/api/workflows/render", {"id": "town", "values": {"story": "A kid finds a door"}})
    assert status == 200 and "A kid finds a door" in data["prompt"]
    assert data["prompt"] == fill(cards()["town"], {"story": "A kid finds a door"})
    assert client.post("/api/workflows/render", {"id": "blockframe", "values": {"which": "ideas"}})[0] == 200
    assert client.post("/api/workflows/render", {"id": "nope"})[0] == 400
    assert client.post("/api/workflows/render", {"id": "town", "values": ["x"]})[0] == 400


def test_run_opens_the_agent_in_the_workspace(client, studio, monkeypatch):
    launched = []
    monkeypatch.setattr(agents, "launch", lambda root, agent, text: launched.append((root, agent, text)))
    status, _ = client.post("/api/workflows/run", {"id": "viral", "values": {"rule": "In this world, cats vote."},
                                                    "agent": "codex"})
    assert status == 200
    ((root, agent, text),) = launched
    assert (root, agent) == (studio, "codex") and "In this world, cats vote." in text
