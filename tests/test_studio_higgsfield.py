"""The header's Higgsfield meter: this month's credits from the balance and the transactions, and the saved sign-in."""

import datetime as dt
import json
import urllib.parse

import pytest

from reelcut.studio import higgsfield

NOW = dt.datetime(2026, 12, 10, 12, 0, tzinfo=dt.UTC)
GRANT = {"display_name": "Subscription Credits", "credits": 9000, "action": "grant", "created_at": "2026-11-30T17:05:29.181211Z"}
RESET = {"display_name": "Subscription Credits Reset", "credits": -418.84, "action": "deduct", "created_at": "2026-11-30T17:05:29.158949Z"}


def _spend(credits, at="2026-12-06T20:00:00Z", action="spend"):
    return {"display_name": "Wan 3.0 Video", "credits": credits, "action": action, "created_at": at}


def test_month_counts_spending_since_the_grant():
    items = [_spend(-50), _spend(20, action="refund"), {"display_name": "Top-up", "credits": 500, "action": "grant", "created_at": "2026-12-02T00:00:00Z"},
             _spend(-1.45), GRANT, RESET, _spend(-999, "2026-11-28T00:00:00Z")]
    m = higgsfield.month(9468.55, items, "ultra")
    assert (m["allotment"], m["spent"], m["left"]) == (9000, 31.45, 8968.55)  # the top-up and last month's charge don't count
    assert m["fraction_left"] == 0.9965 and m["plan"] == "ultra" and m["balance"] == 9468.55
    assert m["granted"] == "2026-11-30T17:05:29Z" and m["resets"] == "2026-12-30T17:05:29Z"


def test_month_without_a_grant_knows_only_the_balance():
    m = higgsfield.month(120, [_spend(-5), RESET])
    assert m["balance"] == 120 and m["allotment"] is None and m["left"] is None and m["resets"] is None


def test_month_never_goes_below_nothing_or_above_the_allotment():
    assert higgsfield.month(0, [_spend(-9500), GRANT])["left"] == 0
    assert higgsfield.month(9000, [_spend(30, action="refund"), GRANT])["left"] == 9000


def test_reset_day_at_a_month_end():
    late = {**GRANT, "created_at": "2027-01-31T08:00:00Z"}
    assert higgsfield.month(9000, [late])["resets"] == "2027-02-28T08:00:00Z"
    assert higgsfield.month(9000, [{**GRANT, "created_at": "2026-12-15T08:00:00Z"}])["resets"] == "2027-01-15T08:00:00Z"


class Fake:
    """Higgsfield's token endpoint and MCP server, with two pages of transactions."""

    def __init__(self, refresh="r1", sse=False):
        self.refresh, self.sse, self.calls, self.renewals, self.reject_first_token = refresh, sse, [], 0, False

    def __call__(self, url, headers, body, timeout):
        if url.endswith("/oauth/token"):
            form = dict(urllib.parse.parse_qsl(body.decode()))
            if form["refresh_token"] != self.refresh:
                return 400, {}, b'{"error": "invalid_grant"}'
            self.renewals += 1
            self.refresh = f"r{self.renewals + 1}"
            return 200, {}, json.dumps({"access_token": f"a{self.renewals}", "refresh_token": self.refresh, "expires_in": 3600}).encode()
        msg = json.loads(body)
        self.calls.append((msg.get("method"), headers.get("Authorization"), headers.get("Mcp-Session-Id")))
        if self.reject_first_token and headers["Authorization"] == "Bearer old":
            return 401, {}, b""
        if msg["method"] == "initialize":
            return 200, {"mcp-session-id": "s1"}, json.dumps({"jsonrpc": "2.0", "id": msg["id"], "result": {}}).encode()
        if msg["method"] != "tools/call":
            return 202, {}, b""
        name, args = msg["params"]["name"], msg["params"]["arguments"]
        if name == "balance":
            data = {"credits": 8468.55, "subscription_plan_type": "ultra"}
        elif not args.get("cursor"):
            data = {"items": [_spend(-500), _spend(-31.45)], "next_cursor": 100}
        else:
            data = {"items": [GRANT, RESET], "next_cursor": 200}
        answer = json.dumps({"jsonrpc": "2.0", "id": msg["id"], "result": {"content": [{"type": "text", "text": json.dumps(data)}]}})
        return 200, {}, (f"event: message\ndata: {answer}\n\n" if self.sse else answer).encode()


def _account(tmp_path, **over):
    path = tmp_path / "higgsfield.json"
    path.write_text(json.dumps({"clientId": "c", "refreshToken": "r1", "accessToken": "old", "accessExpires": "2026-12-08T19:25:07Z",
                                "budget": 0, "dollarsPerCredit": 0.05, "since": "", **over}))
    return path


@pytest.mark.parametrize("sse", [False, True])
def test_fetch_renews_saves_the_new_tokens_and_reads_back_to_the_grant(tmp_path, sse):
    path, fake = _account(tmp_path), Fake(sse=sse)
    m = higgsfield.fetch(path, fake, NOW)
    assert (m["allotment"], m["spent"], m["left"], m["plan"]) == (9000, 531.45, 8468.55, "ultra")
    saved = json.loads(path.read_text())
    assert (saved["refreshToken"], saved["accessToken"], saved["accessExpires"]) == ("r2", "a1", "2026-12-10T12:59:00Z")
    assert saved["dollarsPerCredit"] == 0.05 and saved["clientId"] == "c"  # the old app's own settings stay
    assert path.stat().st_mode & 0o777 == 0o600
    tools = [c for c in fake.calls if c[0] == "tools/call"]
    assert len(tools) == 3 and all(c[1] == "Bearer a1" and c[2] == "s1" for c in tools)  # it stops at the page with the grant


def test_a_token_that_still_lasts_is_not_renewed(tmp_path):
    path, fake = _account(tmp_path, accessExpires="2026-12-10T13:00:00Z"), Fake()
    assert higgsfield.access_token(path, fake, NOW) == "old" and fake.renewals == 0


def test_a_refused_token_is_renewed_once(tmp_path):
    path, fake = _account(tmp_path, accessExpires="2026-12-10T13:00:00Z"), Fake()
    fake.reject_first_token = True
    assert higgsfield.fetch(path, fake, NOW)["left"] == 8468.55 and fake.renewals == 1


def test_a_dead_sign_in_is_reported_and_the_file_left_alone(tmp_path):
    path = _account(tmp_path, refreshToken="gone")
    before = path.read_text()
    with pytest.raises(higgsfield.HiggsfieldError, match="sign in again"):
        higgsfield.fetch(path, Fake(), NOW)
    assert path.read_text() == before


def test_status_and_the_route(client, tmp_path, monkeypatch):
    assert client.get("/api/higgsfield") == (200, {"ok": True, "connected": False})  # no sign-in on this computer
    path, fake = _account(tmp_path), Fake()
    monkeypatch.setattr(higgsfield, "ACCOUNT", path)
    monkeypatch.setattr(higgsfield, "urlopen_transport", fake)
    status, data = client.get("/api/higgsfield")
    assert status == 200 and data["connected"] and data["left"] == 8468.55 and data["fraction_left"] == 0.9409 and "error" not in data
    asked = len(fake.calls)
    assert client.get("/api/higgsfield")[1]["left"] == 8468.55 and len(fake.calls) == asked  # reused for two minutes
    fake.refresh = "revoked"
    path.write_text(json.dumps({**json.loads(path.read_text()), "accessExpires": "2020-01-01T00:00:00Z"}))
    status, data = client.get("/api/higgsfield?refresh=1")
    assert status == 200 and "sign in again" in data["error"] and data["left"] == 8468.55  # the last good numbers stay
