"""The window's route table. Page modules (api_*.py) register handlers here; app.py serves them."""

from __future__ import annotations

import threading
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from .jobs import Jobs


@dataclass
class App:
    root: Path
    port: int
    jobs: Jobs
    lock: threading.Lock = field(default_factory=threading.Lock)  # serializes spec/schedule/settings writes
    last_seen: float = field(default_factory=time.monotonic)


@dataclass(frozen=True)
class FileReply:
    """A GET handler's answer when it is a file (thumbnails); app.py streams it."""

    path: Path
    ctype: str


GetHandler = Callable[[App, dict[str, str]], "dict[str, Any] | FileReply"]
PostHandler = Callable[[App, dict[str, Any]], dict[str, Any]]
GET: dict[str, GetHandler] = {}
POST: dict[str, PostHandler] = {}
BODY_LIMIT: dict[str, int] = {}  # routes that take more than app.MAX_BODY (a picture dropped into the window)


def get(path: str) -> Callable[[GetHandler], GetHandler]:
    def register(fn: GetHandler) -> GetHandler:
        GET[path] = fn
        return fn
    return register


def post(path: str) -> Callable[[PostHandler], PostHandler]:
    def register(fn: PostHandler) -> PostHandler:
        POST[path] = fn
        return fn
    return register
