"""The header's Modal meter: this month's spend against the monthly credit, read with `modal billing summary`."""

from __future__ import annotations

import datetime as dt
import json
import shutil
import subprocess
import threading
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

TTL_S = 300
TIMEOUT_S = 25
CONFIG = Path("~/.modal.toml")

_lock = threading.Lock()
_cache: dict[str, Any] = {"at": 0.0, "data": None}


def _num(v: object) -> float:
    try:
        return float(v)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return 0.0


def parse(summary: dict[str, Any], limit: float) -> dict[str, Any]:
    """Spend = what the month's credit paid for plus what was billed past it. Storage and network that fall
    inside Modal's free allowances cost nothing and are left out."""
    adj = summary.get("adjustments") or {}
    spent = abs(_num(adj.get("credits"))) + max(_num(summary.get("billed_cost")), 0.0)
    return {"spent": round(spent, 2), "limit": limit, "fraction": min(spent / limit, 1.0) if limit > 0 else 0.0,
            "metered": round(_num(summary.get("metered_cost")), 2), "billed": round(max(_num(summary.get("billed_cost")), 0.0), 2),
            "breakdown": {k: round(_num(v), 2) for k, v in (summary.get("metered_cost_breakdown") or {}).items() if _num(v) >= 0.005}}


def status(limit: float, force: bool = False, run: Callable[..., subprocess.CompletedProcess] = subprocess.run) -> dict[str, Any]:
    """What the header shows. Never raises: a problem comes back as `error`, beside the last good numbers if any."""
    exe = shutil.which("modal")
    if not exe or not CONFIG.expanduser().is_file():
        return {"connected": False}
    with _lock:
        if not force and _cache["data"] is not None and time.monotonic() - _cache["at"] < TTL_S:
            return {**_cache["data"], **({"limit": limit} if "spent" in _cache["data"] else {})}
        try:
            r = run([exe, "billing", "summary", "--json"], capture_output=True, text=True, timeout=TIMEOUT_S)
            if r.returncode != 0:
                raise ValueError((r.stderr or r.stdout or "modal billing failed").strip().splitlines()[-1][:200])
            data = {"connected": True, **parse(json.loads(r.stdout), limit), "updated": dt.datetime.now(dt.UTC).isoformat(timespec="seconds")}
        except (OSError, subprocess.TimeoutExpired, ValueError) as e:
            data = {"connected": True, **{k: v for k, v in (_cache["data"] or {}).items() if k not in ("connected", "error")},
                    "error": "Modal did not answer in time" if isinstance(e, subprocess.TimeoutExpired) else str(e)}
        _cache.update(at=time.monotonic(), data=data)
        return data
