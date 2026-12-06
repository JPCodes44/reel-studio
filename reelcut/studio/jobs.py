"""Background jobs (render, transcribe, upload): an id, progress the page polls, a log file, a time limit.

The work itself enforces its time limit (every subprocess and HTTP call has a timeout); a job still
running GRACE_S after its limit is reported as timed out, and a late finish doesn't change that.
"""

from __future__ import annotations

import secrets
import threading
import time
import traceback
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

GRACE_S = 30


@dataclass
class Job:
    id: str
    kind: str
    key: str
    timeout: float
    log_path: Path
    status: str = "running"  # running | done | failed | timed out
    progress: float = 0.0
    message: str = ""
    result: dict[str, Any] = field(default_factory=dict)
    started: float = field(default_factory=time.time)
    finished: float | None = None

    def set_progress(self, value: float) -> None:
        self.progress = min(max(float(value), 0.0), 1.0)

    def write(self, line: str) -> None:
        self.log_path.parent.mkdir(parents=True, exist_ok=True)
        with self.log_path.open("a", encoding="utf-8") as f:
            f.write(line.rstrip("\n") + "\n")

    def view(self) -> dict[str, Any]:
        return {"id": self.id, "kind": self.kind, "key": self.key, "status": self.status,
                "progress": round(self.progress, 4), "message": self.message, "result": self.result,
                "started": self.started, "finished": self.finished, "log": str(self.log_path)}


class Jobs:
    def __init__(self, log_dir: Path, keep: int = 100) -> None:
        self.log_dir = log_dir
        self.keep = keep
        self._jobs: dict[str, Job] = {}
        self._lock = threading.Lock()

    def start(self, kind: str, key: str, work: Callable[[Job], dict[str, Any] | None], timeout: float) -> Job:
        with self._lock:
            self._expire()
            for j in self._jobs.values():
                if j.status == "running" and (j.kind, j.key) == (kind, key):
                    raise ValueError(f"{kind} for {key} is already running")
            job_id = secrets.token_hex(6)
            job = Job(job_id, kind, key, float(timeout), self.log_dir / f"{job_id}.log")
            self._jobs[job_id] = job
            self._trim()
        threading.Thread(target=self._run, args=(job, work), daemon=True, name=f"job-{kind}-{job_id}").start()
        return job

    def _run(self, job: Job, work: Callable[[Job], dict[str, Any] | None]) -> None:
        job.write(f"{time.strftime('%Y-%m-%d %H:%M:%S')} {job.kind} {job.key}: started")
        try:
            result = work(job) or {"ok": True}
        except Exception as e:  # a job must never take the server down; the log keeps the traceback
            job.write(traceback.format_exc())
            result = {"ok": False, "errors": [str(e) or type(e).__name__]}
        with self._lock:
            if job.status != "running":
                job.write("finished after it was given up on; result ignored")
                return
            ok = bool(result.get("ok", True))
            job.result = result
            job.status = "done" if ok else "failed"
            job.message = str(result.get("message", "")) if ok else "; ".join(map(str, result.get("errors", [])))
            if ok:
                job.progress = 1.0
            job.finished = time.time()
        job.write(f"{time.strftime('%Y-%m-%d %H:%M:%S')} {job.status} {job.message}".rstrip())

    def _expire(self) -> None:
        now = time.time()
        for j in self._jobs.values():
            if j.status == "running" and now - j.started > j.timeout + GRACE_S:
                j.status, j.message, j.finished = "timed out", f"gave up after {j.timeout:g} s", now

    def _trim(self) -> None:
        done = sorted((j for j in self._jobs.values() if j.status != "running"), key=lambda j: j.started)
        for j in done[: max(0, len(self._jobs) - self.keep)]:
            del self._jobs[j.id]

    def get(self, job_id: str) -> Job | None:
        with self._lock:
            self._expire()
            return self._jobs.get(job_id)

    def list(self) -> list[dict[str, Any]]:
        with self._lock:
            self._expire()
            return [j.view() for j in sorted(self._jobs.values(), key=lambda j: j.started, reverse=True)]
