import json
import subprocess

from reelcut.studio import modalusage

SUMMARY = {"metered_cost": "1.45714280", "billed_cost": "0E-8",
           "adjustments": {"network_egress_allowance": "-0.14426839", "credits": "-1.04000000", "free_storage": "-0.27287441"},
           "metered_cost_breakdown": {"ephemeral_apps": "1.04071814", "network_egress": "0.14426839", "llm_tokens": "0E-8", "volumes": "0.27287441"}}


def test_spend_is_credit_used_plus_billed():
    got = modalusage.parse(SUMMARY, 30)
    assert (got["spent"], got["limit"], got["metered"], got["billed"]) == (1.04, 30, 1.46, 0.0)
    assert round(got["fraction"], 4) == 0.0347
    assert got["breakdown"] == {"ephemeral_apps": 1.04, "network_egress": 0.14, "volumes": 0.27}
    over = modalusage.parse({**SUMMARY, "billed_cost": "12.5", "adjustments": {"credits": "-30"}}, 30)
    assert (over["spent"], over["fraction"]) == (42.5, 1.0)


def test_not_set_up_is_hidden():
    assert modalusage.status(30) == {"connected": False}  # conftest points CONFIG at a file that is not there


def test_status_keeps_last_numbers_on_error(tmp_path, monkeypatch):
    cfg = tmp_path / "modal.toml"
    cfg.write_text("")
    monkeypatch.setattr(modalusage, "CONFIG", cfg)
    monkeypatch.setattr(modalusage.shutil, "which", lambda name: "/bin/modal")
    monkeypatch.setattr(modalusage, "_cache", {"at": 0.0, "data": None})
    good = lambda *a, **k: subprocess.CompletedProcess(a, 0, json.dumps(SUMMARY), "")
    assert modalusage.status(30, force=True, run=good)["spent"] == 1.04
    assert modalusage.status(30, run=lambda *a, **k: 1 / 0)["spent"] == 1.04  # inside five minutes: no second call
    bad = lambda *a, **k: subprocess.CompletedProcess(a, 1, "", "Error: token expired")
    got = modalusage.status(30, force=True, run=bad)
    assert got["spent"] == 1.04 and got["error"] == "Error: token expired"
