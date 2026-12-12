"""Download one Instagram or YouTube video into the media folder's downloads/ with yt-dlp: as an MP4 with sound,
or only its sound as an MP3."""

from __future__ import annotations

import re
import shutil
import subprocess
import threading
from collections.abc import Callable
from pathlib import Path
from urllib.parse import urlsplit

BIN = "yt-dlp"
FOLDER = "downloads"
TIMEOUT_S = 900
HOSTS = ("instagram.com", "youtube.com", "youtu.be")
_PROGRESS = re.compile(r"^RSPROG\s+([\d.]+)%")


class DownloadError(ValueError):
    pass


def check_url(url: object) -> str:
    """The link, if it is an http(s) page on Instagram or YouTube; anything else is refused."""
    text = str(url or "").strip()
    if not text:
        raise DownloadError("paste an Instagram or YouTube link")
    parts = urlsplit(text if "://" in text else f"https://{text}")
    host = (parts.hostname or "").lower()
    if parts.scheme not in ("http", "https") or not any(host == h or host.endswith("." + h) for h in HOSTS):
        raise DownloadError("only Instagram and YouTube links can be downloaded")
    if parts.path in ("", "/") and not parts.query:
        raise DownloadError("that link is a home page, not a video")
    return parts.geturl()


def command(url: str, dest: Path, audio: bool = False) -> list[str]:
    wanted = (["-f", "bestaudio/best", "-x", "--audio-format", "mp3", "--audio-quality", "0"] if audio else
              ["-S", "vcodec:h264,res,acodec:aac", "--merge-output-format", "mp4", "--remux-video", "mp4"])
    return [BIN, "--ignore-config", "--color", "never", "--no-playlist", "--no-overwrites", "--restrict-filenames", "--no-mtime",  # dated when downloaded, so it sorts as the newest
            "--socket-timeout", "30", "--match-filter", "!is_live",
            *wanted,
            "-P", str(dest), "-P", "temp:.tmp",  # parts stay in a hidden folder, so the Media list never shows them
            "-o", "%(title).60B-%(id)s.%(ext)s",
            "--newline", "--progress", "--progress-template", "download:RSPROG %(progress._percent_str)s",
            "--print", "after_move:RSFILE %(filepath)s", "--", url]


def fetch(url: str, dest: Path, progress: Callable[[float], None] = lambda p: None,
          log: Callable[[str], None] = lambda line: None, timeout: float = TIMEOUT_S, audio: bool = False) -> Path:
    """Run yt-dlp and return the finished file. Video and sound usually arrive as two downloads, so the
    percentage restarts; each restart counts as the next half. With audio, only the sound is fetched (one
    download) and saved as an MP3."""
    if shutil.which(BIN) is None:
        raise DownloadError("yt-dlp isn't installed (sudo pacman -S yt-dlp)")
    dest.mkdir(parents=True, exist_ok=True)
    proc = subprocess.Popen(command(url, dest, audio), stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                            errors="replace", stdin=subprocess.DEVNULL)
    timed_out = threading.Event()

    def give_up() -> None:
        timed_out.set()
        proc.kill()

    timer = threading.Timer(timeout, give_up)
    timer.start()
    found, error, stage, last = None, "", 0, 0.0
    try:
        assert proc.stdout is not None
        for raw in proc.stdout:
            line = raw.strip()
            m = _PROGRESS.match(line)
            if m:
                pct = float(m.group(1))
                if pct < last:
                    stage += 1
                last = pct
                progress(min(0.97, pct / 100 if audio else (min(stage, 1) + pct / 100) / 2))
                continue
            if not line:
                continue
            log(line)
            if line.startswith("RSFILE "):
                found = Path(line[7:])
            elif line.startswith("ERROR:"):
                error = line[6:].strip()
        code = proc.wait()
    finally:
        timer.cancel()
        if proc.poll() is None:
            proc.kill()
    if timed_out.is_set():
        raise DownloadError(f"the download took longer than {timeout:g} s and was stopped")
    if code != 0 or found is None or not found.is_file():
        raise DownloadError(error or "yt-dlp could not download that link")
    return found
