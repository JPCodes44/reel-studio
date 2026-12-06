"""Speech to word timestamps (whisper-cli) and silences (ffmpeg silencedetect), saved next to the media.

<file>.words.json holds words in the file's own seconds. A reel's words.json maps them onto the reel's
timeline through its clips (in/out, speed, transitions), so captions line up with the cut.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import tempfile
from collections.abc import Callable
from pathlib import Path
from typing import Any

from ..core import timeline
from ..core.model import Project
from .convert import Probe, to_project
from .probecache import cached_probe
from .settings import Settings, whisper_model
from .spec import load_spec
from .workspace import WorkspaceError, atomic_write, media_path, media_rel, reel_dir

WHISPER = "whisper-cli"
FFMPEG_TIMEOUT_S = 300
Runner = Callable[..., subprocess.CompletedProcess]
_NOISE = re.compile(r"\[.*\]|\(.*\)")  # [BLANK_AUDIO], (music)
_PUNCT = re.compile(r"[^\w]+")
_SIL_START = re.compile(r"silence_start: (-?[\d.]+)")
_SIL_END = re.compile(r"silence_end: (-?[\d.]+)")


class TranscribeError(ValueError):
    pass


def _tail(text: str) -> str:
    return "\n".join((text or "").strip().splitlines()[-8:])


def words_sidecar(path: Path) -> Path:
    return path.with_name(path.name + ".words.json")


def silences_sidecar(path: Path) -> Path:
    return path.with_name(path.name + ".silences.json")


def whisper_args(model: str, wav: str | Path, base: str | Path, language: str, threads: int) -> list[str]:
    lang = "en" if Path(model).name.endswith(".en.bin") else language
    return [WHISPER, "-m", model, "-f", str(wav), "-l", lang, "-ml", "1", "-sow", "-oj", "-of", str(base),
            "-np", "-t", str(threads)]


def parse_whisper_json(data: dict[str, Any]) -> list[dict[str, Any]]:
    """whisper-cli -ml 1 -sow -oj gives one segment per word; offsets are milliseconds."""
    out: list[dict[str, Any]] = []
    for seg in data.get("transcription", []):
        raw = str(seg.get("text", ""))
        text = raw.strip()
        if not text or _NOISE.fullmatch(text):
            continue
        offsets = seg.get("offsets") or {}
        start = float(offsets.get("from", 0)) / 1000
        end = max(float(offsets.get("to", 0)) / 1000, start)
        # punctuation, or a word piece with no leading space ("don" + "'t"): glue it onto the word before
        if out and (_PUNCT.fullmatch(text) or text[0] in "'\u2019" or not raw.startswith(" ")):
            out[-1]["text"] += text
            out[-1]["end"] = round(max(out[-1]["end"], end), 3)
            continue
        out.append({"text": text, "start": round(start, 3), "end": round(end, 3)})
    return out


def transcribe_file(path: Path, model: str | None, language: str = "auto", *, run: Runner = subprocess.run,
                    duration: float | None = None) -> list[dict[str, Any]]:
    if not model or not Path(model).is_file():
        raise TranscribeError("No speech model found: set one in Media → Speech model (a whisper.cpp ggml-*.bin file)")
    threads = max(1, min(8, (os.cpu_count() or 2) - 1))
    try:
        with tempfile.TemporaryDirectory(prefix="reelcut-words-") as work:
            wav, base = Path(work) / "audio.wav", Path(work) / "words"
            r = run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-nostdin", "-y", "-i", str(path), "-vn",
                     "-ac", "1", "-ar", "16000", "-c:a", "pcm_s16le", str(wav)],
                    capture_output=True, text=True, timeout=FFMPEG_TIMEOUT_S)
            if r.returncode != 0:
                raise TranscribeError(f"Preparing audio failed: {_tail(r.stderr)}")
            r = run(whisper_args(model, wav, base, language, threads), capture_output=True, text=True,
                    timeout=max(600.0, (duration or 0.0) * 10))
            out = Path(str(base) + ".json")
            if r.returncode != 0 or not out.is_file():
                raise TranscribeError(f"Transcription failed: {_tail(r.stderr)}")
            return parse_whisper_json(json.loads(out.read_text(encoding="utf-8", errors="replace")))
    except subprocess.TimeoutExpired:
        raise TranscribeError(f"Transcribing {path.name} took too long and was stopped") from None
    except FileNotFoundError as e:
        tool = e.filename or "ffmpeg or whisper-cli"
        raise TranscribeError(f"Couldn't run the transcription: {tool} is not installed (whisper-cpp provides whisper-cli)") from None
    except OSError as e:
        raise TranscribeError(f"Couldn't run the transcription: {e}") from None


def _audio_file(root: Path, rel: str, probe: Probe) -> tuple[Path, float]:
    path = media_path(root, rel)
    if not path.is_file():
        raise TranscribeError(f"media/{rel} doesn't exist")
    info = probe(str(path))
    if not info.has_audio:
        raise TranscribeError(f"media/{rel} has no sound")
    return path, info.duration


def transcribe_media(root: Path, rel: str, settings: Settings, *, run: Runner = subprocess.run,
                     probe: Probe | None = None) -> Path:
    path, duration = _audio_file(root, rel, probe or cached_probe)
    model = whisper_model(settings)
    found = transcribe_file(path, model, settings.whisper_language, run=run, duration=duration)
    sidecar = words_sidecar(path)
    atomic_write(sidecar, json.dumps({"version": 1, "source": path.name, "model": Path(str(model)).name,
                                      "words": found}, ensure_ascii=False, indent=1) + "\n")
    return sidecar


def load_sidecar_words(path: Path) -> list[dict[str, Any]]:
    data = json.loads(path.read_text(encoding="utf-8"))
    return [{"text": str(w["text"]), "start": float(w["start"]), "end": float(w["end"])} for w in data["words"]]


def map_words(project: Project, sidecars: dict[str, list[dict[str, Any]]]) -> list[dict[str, Any]]:
    """Words inside each audible main clip's range, moved onto the reel's timeline."""
    starts = timeline.clip_starts(project.clips)
    out = []
    for i, clip in enumerate(project.clips):
        if not clip.audio or clip.still:
            continue
        for w in sidecars.get(clip.path, []):
            if w["start"] < clip.in_ - 1e-6 or w["start"] >= clip.out:
                continue
            t0 = starts[i] + (w["start"] - clip.in_) / clip.speed
            t1 = starts[i] + (min(w["end"], clip.out) - clip.in_) / clip.speed
            out.append({"text": w["text"], "start": round(t0, 3), "end": round(max(t1, t0), 3)})
    return sorted(out, key=lambda w: w["start"])


def transcribe_reel(root: Path, slug: str, settings: Settings, *, run: Runner = subprocess.run,
                    probe: Probe | None = None, progress: Callable[[float], None] | None = None,
                    force: bool = False) -> int:
    probe = probe or cached_probe
    folder = reel_dir(root, slug)
    spec = load_spec(folder / "spec.json")
    # Captions off while converting: an old or broken words.json must not block making a new one.
    quiet = spec.model_copy(update={"captions": spec.captions.model_copy(update={"source": "none"})})
    project = to_project(quiet, root, slug, probe=probe)
    audible = sorted({c.path for c in project.clips if c.audio and not c.still})
    if not audible:
        raise TranscribeError("this reel has no sound: none of its clips is audible")
    sidecars = {}
    for n, path in enumerate(audible):
        side = words_sidecar(Path(path))
        if force or not side.is_file():
            try:
                rel = media_rel(root, Path(path))
            except ValueError:
                raise TranscribeError(f"{Path(path).name} is not inside media/: copy it there (links to outside files don't count)") from None
            transcribe_media(root, rel, settings, run=run, probe=probe)
        sidecars[path] = load_sidecar_words(side)
        if progress:
            progress((n + 1) / (len(audible) + 1))
    found = map_words(project, sidecars)
    atomic_write(folder / "words.json", json.dumps({"version": 1, "words": found}, ensure_ascii=False, indent=1) + "\n")
    return len(found)


def parse_silences(log: str, duration: float) -> list[tuple[float, float]]:
    out: list[tuple[float, float]] = []
    start: float | None = None
    for line in log.splitlines():
        m = _SIL_START.search(line)
        if m:
            start = max(0.0, float(m.group(1)))
            continue
        m = _SIL_END.search(line)
        if m and start is not None:
            out.append((round(start, 3), round(float(m.group(1)), 3)))
            start = None
    if start is not None and duration > start:
        out.append((round(start, 3), round(duration, 3)))
    return out


def keep_ranges(silences: list[tuple[float, float]], duration: float, min_keep: float = 0.1) -> list[tuple[float, float]]:
    keep, t = [], 0.0
    for s, e in silences:
        if s - t >= min_keep:
            keep.append((round(t, 3), round(s, 3)))
        t = max(t, e)
    if duration - t >= min_keep:
        keep.append((round(t, 3), round(duration, 3)))
    return keep


def find_silences(root: Path, rel: str, threshold_db: float = -35.0, min_silence: float = 0.4, *,
                  run: Runner = subprocess.run, probe: Probe | None = None) -> Path:
    path, duration = _audio_file(root, rel, probe or cached_probe)
    try:
        r = run(["ffmpeg", "-hide_banner", "-nostdin", "-nostats", "-i", str(path), "-vn",
                 "-af", f"silencedetect=n={threshold_db:g}dB:d={min_silence:g}", "-f", "null", "-"],
                capture_output=True, text=True, timeout=max(120.0, duration * 2))
    except subprocess.TimeoutExpired:
        raise TranscribeError(f"Finding silences in {path.name} took too long") from None
    if r.returncode != 0:
        raise TranscribeError(f"Finding silences failed: {_tail(r.stderr)}")
    silences = parse_silences(r.stderr, duration)
    sidecar = silences_sidecar(path)
    atomic_write(sidecar, json.dumps({
        "version": 1, "source": path.name, "threshold_db": threshold_db, "min_silence": min_silence,
        "duration": round(duration, 3), "silences": [list(s) for s in silences],
        "keep": [list(k) for k in keep_ranges(silences, duration)]}, indent=1) + "\n")
    return sidecar


def media_rel_of(root: Path, target: str) -> str:
    """A media file given as a path (absolute, or relative to the current folder) or relative to media/."""
    p = Path(target).expanduser()
    if p.is_file():
        try:
            return media_rel(root, p)
        except ValueError:
            raise WorkspaceError(f"{target} is not inside {root / 'media'}: copy it there first") from None
    return target
