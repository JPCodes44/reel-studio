import threading
import time

import pytest

from reelcut.studio import jobs as jobs_mod
from reelcut.studio.jobs import Jobs


def wait(job, jobs, timeout=5.0):
    end = time.time() + timeout
    while time.time() < end:
        j = jobs.get(job.id)
        if j.status != "running":
            return j
        time.sleep(0.02)
    raise AssertionError("job never finished")


def test_job_runs_and_reports(tmp_path):
    jobs = Jobs(tmp_path / "logs")

    def work(job):
        job.set_progress(0.5)
        job.write("halfway")
        return {"ok": True, "output": "x.mp4"}

    job = wait(jobs.start("render", "demo", work, timeout=10), jobs)
    assert (job.status, job.progress, job.result["output"]) == ("done", 1.0, "x.mp4")
    assert "halfway" in job.log_path.read_text()
    assert jobs.list()[0]["id"] == job.id


def test_failed_result_and_exceptions(tmp_path):
    jobs = Jobs(tmp_path / "logs")
    failed = wait(jobs.start("render", "a", lambda job: {"ok": False, "errors": ["lint: bad"]}, 10), jobs)
    assert (failed.status, failed.message) == ("failed", "lint: bad")

    def boom(job):
        raise RuntimeError("kaput")

    crashed = wait(jobs.start("render", "b", boom, 10), jobs)
    assert (crashed.status, crashed.message) == ("failed", "kaput")
    assert "Traceback" in crashed.log_path.read_text()


def test_same_job_twice_is_refused(tmp_path):
    jobs = Jobs(tmp_path / "logs")
    gate = threading.Event()
    first = jobs.start("render", "demo", lambda job: gate.wait(5) and {"ok": True}, 10)
    with pytest.raises(ValueError, match="already running"):
        jobs.start("render", "demo", lambda job: {"ok": True}, 10)
    jobs.start("render", "other", lambda job: {"ok": True}, 10)  # a different reel is fine
    gate.set()
    wait(first, jobs)


def test_a_job_past_its_time_limit_is_marked_timed_out(tmp_path, monkeypatch):
    monkeypatch.setattr(jobs_mod, "GRACE_S", 0)
    jobs = Jobs(tmp_path / "logs")
    gate = threading.Event()
    job = jobs.start("transcribe", "x", lambda job: gate.wait(5) and {"ok": True}, timeout=0.05)
    time.sleep(0.1)
    assert jobs.get(job.id).status == "timed out"
    gate.set()
    time.sleep(0.1)
    assert jobs.get(job.id).status == "timed out"  # a late finish doesn't overwrite the verdict


def test_unknown_job(tmp_path):
    assert Jobs(tmp_path).get("nope") is None


def test_timed_out_job_still_blocks_a_duplicate_until_its_worker_ends(tmp_path, monkeypatch):
    monkeypatch.setattr(jobs_mod, "GRACE_S", 0)
    jobs = Jobs(tmp_path / "logs")
    gate = threading.Event()
    job = jobs.start("render", "x", lambda job: gate.wait(5) and {"ok": True}, timeout=0.05)
    time.sleep(0.1)
    assert jobs.get(job.id).status == "timed out"
    with pytest.raises(ValueError, match="already running"):
        jobs.start("render", "x", lambda job: {"ok": True}, 10)
    gate.set()
    time.sleep(0.2)
    wait(jobs.start("render", "x", lambda job: {"ok": True}, 10), jobs)


def test_non_dict_result_fails_the_job(tmp_path):
    jobs = Jobs(tmp_path / "logs")
    job = wait(jobs.start("render", "n", lambda job: "oops", 10), jobs)
    assert job.status == "failed"
