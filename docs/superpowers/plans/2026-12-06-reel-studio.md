# Reel Studio Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A small local app where Claude Code or Codex writes each reel as a validated JSON spec, the existing part-1 engine renders it, and a browser window (Omarchy web app) previews, lints, schedules, posts (Postiz) and logs results that feed the next context pack.

**Architecture:** A new subpackage `reelcut/studio/` holds the reel spec (pydantic), a deterministic spec → `core.model.Project` converter, lint, render, transcription, schedule, performance, a Postiz video client and the context pack; `reelcut/cli.py` gains the studio commands. The window is a stdlib `ThreadingHTTPServer` on 127.0.0.1:8766 (`reelcut/studio/app.py`) serving a single-page UI split into one JS file per page (`reelcut/studio/ui/`). Workflow prompt cards live in `reelcut/workflows/` (TOML + templates). The engine is untouched except one small, tested addition (an output width for draft renders).

**Tech Stack:** Python 3.13 (uv venv), pydantic 2, Pillow/numpy (engine), ffmpeg/ffprobe, whisper-cli (whisper.cpp), stdlib `http.server`/`urllib`, vanilla JS/CSS, pytest (+ node for JS syntax and workflow parity checks when installed).

## Global Constraints

- Repo `/home/jp/reelcut-py`, branch `reel-studio`. Run everything through `uv run`; add dependencies with `uv add`.
- Never modify `/home/jp/reelcut` (the old C++ app) or `/home/jp/CarouselStudio`. Read them only.
- The engine (`reelcut/core`, `reelcut/export.py`, `reelcut/media.py`) is not changed except Task 4's `width` addition. The spec → Project converter builds valid `core.model` objects (absolute media paths, stable ids) and renders through `export.export` / `export.render_frame`.
- Workspace: `~/ReelStudio` by default, `$REELCUT_HOME` when set. Tests always run with `REELCUT_HOME` pointing into `tmp_path` (autouse fixture from Task 1) and never touch `~/ReelStudio`, `~/.config` or any real settings file.
- Tests never hit the network and never post live: Postiz is tested only against recorded/fake responses through an injected transport, and `urllib.request.urlopen` is patched to fail in every test.
- Every subprocess and HTTP call has a timeout. The only exceptions are detached launches that the app does not wait on (agent terminal, `xdg-open`), started with `start_new_session=True`.
- The window server binds 127.0.0.1, port **8766**, rejects any `Host` header other than `127.0.0.1:<port>` / `localhost:<port>`, and every state-changing request (all POSTs) must carry the header `X-RS: 1`.
- Tests that run real ffmpeg renders or whisper are marked `@pytest.mark.slow`. `uv run pytest -m "not slow"` stays fast.
- The installer script `bin/install-omarchy-app` is written (Task 15) but no task runs it. The coordinator installs at the end.
- `whisper-cli` is `/usr/bin/whisper-cli`; it has no built-in model search (default `-m models/ggml-base.en.bin`, relative). The model path is the setting `whisper_model`; empty means "discover", checking in order: `~/.local/share/reelcut/models/ggml-base.bin`, `~/.local/share/reelcut/models/ggml-small.en.bin`, `~/.local/share/reelcut/models/ggml-base.en.bin`, `~/.local/share/voxtype/models/ggml-base.en.bin`, `~/.local/share/whisper.cpp/models/ggml-base.en.bin`, `~/.cache/whisper/ggml-base.en.bin`, `/usr/share/whisper.cpp/models/ggml-base.en.bin` (the first three exist on this machine today).
- BlockFrame prompt text (the user's purchased course material) is copied into the repo at implementation time (Task 14) from `~/.claude/skills/blockframe-video/{prompts,cast,worlds}/` into `reelcut/workflows/blockframe/`. It is never pasted into this plan, and that is acceptable only because `JPCodes44/reelcut-py` is a private repo: keep it private. Tests use a fake folder with made-up text.
- Commit after every task on `reel-studio`, with a plain-English message whose last line is `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`.

## Decisions (made while planning, recorded here)

| Topic | Decision |
| --- | --- |
| Package layout | `reelcut/studio/` (spec, convert, lint, render, words, settings, schedule, performance, results, postiz, context, agents, jobs, routes, app, api_*.py, ui/) and `reelcut/workflows/` |
| Spec version field | `version: 1` (a field named `schema` would shadow pydantic's `BaseModel.schema`) |
| `look` | One of the engine's 20 filter names (`constants.FILTERS`), mapped to `Look(filter=...)` |
| Text `entrance` | One of the engine's `ANIMATIONS` (`none`, `fade`, `pop`, `slide`) → `Text.animation`; `color` → `Text.fill` |
| Clip `volume` | The engine has no per-clip gain: `volume == 0` mutes the clip (`audio=False`), anything above plays at full volume and lint warns when `0 < volume < 1` |
| Clip `motion` | Added to the spec clip (photo Ken Burns), engine `MOTIONS` |
| Overlays | Picture-in-picture clips with no sound; placed greedily on overlay tracks so clips on one track never overlap |
| Captions | `source: "words.json"` reads `reels/<slug>/words.json` (reel-timeline seconds). `y: null` puts captions at the platform's caption home (`importer._caption_home`) |
| Stable ids | `trk_main`, `trk_ov<k>`, `clip_<i>`, `ovl_<i>`, `txt_<i>` (by spec position), so converting twice gives identical projects |
| Words | `reelcut transcribe <media file>` writes `<file>.words.json` (source seconds) next to the media file. `reelcut transcribe <slug>` transcribes any audio clip lacking a sidecar, then maps the words onto the reel timeline into `reels/<slug>/words.json` |
| Silences | `reelcut silences <file>` writes `<file>.silences.json` (silences and keep ranges) for the AI to cut with |
| Whisper | Default discovered model prefers multilingual `ggml-base.bin` (the old app's model; Hinglish reels need it); language setting `auto`, forced to `en` for `.en` models |
| CLI name clashes | `reelcut new <slug>` (no media files) makes a studio reel; `reelcut new <project> <files...>` keeps the old behaviour. `reelcut frame <slug> <t>` (no output) renders `reels/<slug>/out/frame-<t>.png`; with an output path it is the old command |
| Draft render | `export(..., width=540)` (Task 4) scales the final picture and encodes libx264 `veryfast`; output `out/draft.mp4` |
| Platform limits | Length: instagram 180 s, facebook 90 s, youtube 180 s, tiktok 600 s. Caption + hashtags: instagram 2200, tiktok 2200, youtube 5000, facebook 5000. Hashtags: instagram > 30 is an error, youtube > 15 a warning. Safe zone: the C++ table (`importer._SAFE_ZONES`) plus 220 px top margin |
| Lint levels | Text centre outside the safe zone = error; estimated text box crossing it = warning |
| Schedule | `schedule.json` at the workspace root; one entry may target several platforms; Postiz gets one request with one `posts[]` item per platform. Statuses: planned, queued (in Postiz), posted, failed (reason kept, can be re-sent). A spec newer than its render is refused before upload |
| Postiz video | Upload the MP4 once (`POST /upload`), then `POST /posts` with `value[0].image = [upload]` per platform; `first_comment` becomes `value[1]` (Postiz threads/comments). Provider settings: tiktok (method/privacy), instagram `post_type: post`, youtube (title, privacy, not made for kids), facebook (none) |
| Settings | `settings.json` in the workspace, mode 600; API key never returned to the page (only a `••••1234` hint) |
| Performance | `performance/log.jsonl`; logging the same reel/platform again records newer numbers and analytics use the latest line per (slug, platform) |
| Verdicts | Against the median of latest views (needs ≥ 3 posts): ≥ 2× winner, ≥ 0.8× solid, ≥ 0.4× below par, else flop |
| Best times | Average views by posting hour (from `posted_at`), top 3 hours; falls back to the settings slots `09:00, 12:30, 19:00` |
| Agent commands | Agents run in the workspace, where `reelcut` may not be on PATH: prompts and `AGENTS.md` use `uv run --project <repo> reelcut` |
| Workflows | `reelcut/workflows/*.toml` + templates with a tiny syntax (`{{x}}`, `{{x.text}}`, `{{#if}}`, `{{#eq}}`, `[computed]`). Viral and Town texts are ported verbatim from the old app's JS (they are the user's own), verified byte-for-byte against the original JS with node. BlockFrame uses a Python builder that fills the course files copied into `reelcut/workflows/blockframe/` (prompts/, cast/, worlds/) |
| UI files | `ui/index.html`, `ui/style.css`, `ui/app.js` (shared), one `ui/<page>.js` per page; the server only serves names matching `^[a-z]+\.(js|css)$` |

---

## File Structure

```
reelcut/
  cli.py                      (modify) studio commands wired in
  core/render/graph.py        (modify, Task 4) Assets.width
  export.py                   (modify, Task 4) export(width=...)
  studio/
    __init__.py
    workspace.py              paths, slugs, media paths, atomic writes
    spec.py                   ReelSpec (pydantic), load/save with revisions, caption_text
    probecache.py             ffprobe cached per file version
    convert.py                ReelSpec -> core.model.Project
    lint.py                   Issue, lint()
    render.py                 render_reel, frame_reel, poster, caption.txt
    commands.py               argparse subcommands for the studio
    jobs.py                   background jobs with progress, log, timeout
    routes.py                 App, GET/POST route registry, FileReply
    app.py                    HTTP handler (guard, files with Range, UI), serve()
    agents.py                 prompts + launching Claude/Codex in a terminal
    api_reels.py              Reels page API
    settings.py               Settings (Postiz, whisper, slots)
    words.py                  whisper transcription, reel word mapping, silences
    thumbs.py                 media thumbnails
    api_media.py              Media page API
    postiz.py                 Postiz client for video posts
    schedule.py               schedule.json
    performance.py            performance/log.jsonl, best times
    api_schedule.py           Schedule page API + settings API
    results.py                per-platform / per-reel stats, verdicts, top hooks
    api_results.py            Results page API
    context.py                .context/pack.md + workspace AGENTS.md
    api_workflows.py          Workflows page API
    icon.py                   app icon
    ui/index.html style.css app.js reels.js media.js schedule.js results.js workflows.js
  workflows/
    __init__.py engine.py blockframe.py
    viral.toml viral.txt town.toml town.txt blockframe.toml
    blockframe/prompts/*  blockframe/cast/*.md  blockframe/worlds/*.md   (copied from the skill folder in Task 14)
bin/reel-studio  bin/install-omarchy-app  assets/icon.png (generated by `reelcut icon`)
tests/test_studio_*.py  tests/test_workflows.py  tests/js/run_workflow.mjs  tests/fixtures/postiz/*.json
```

---

### Task 1: Workspace and the reel spec

**Files:**
- Modify: `pyproject.toml` (via `uv add pydantic`)
- Create: `reelcut/studio/__init__.py`, `reelcut/studio/workspace.py`, `reelcut/studio/spec.py`
- Modify: `tests/conftest.py` (autouse isolation + `studio` fixture)
- Test: `tests/test_studio_spec.py`

**Interfaces:**
- Consumes: `reelcut.core.constants` (PLATFORMS, TRANSITIONS, MOTIONS, TEXT_STYLES, ANIMATIONS, CAPTION_STYLES, FILTERS, MIN_CLIP_SECONDS, TRANSITION_*).
- Produces:
  - `workspace.WorkspaceError(ValueError)`, `workspace.home() -> Path`, `workspace.ensure(root: Path | None = None) -> Path`, `workspace.check_slug(slug) -> str`, `workspace.reel_dir(root, slug) -> Path`, `workspace.slugs(root) -> list[str]`, `workspace.media_path(root, rel: str) -> Path`, `workspace.media_rel(root, path: Path) -> str`, `workspace.atomic_write(path: Path, text: str, mode: int = 0o644) -> None`, `workspace.SLUG` (compiled regex).
  - `spec.ReelSpec` with `SpecClip`, `SpecOverlay`, `SpecText`, `SpecCaptions`, `SpecMusic`, `SpecPost`; `spec.load_spec(path) -> ReelSpec`, `spec.dump_spec(spec) -> str`, `spec.save_spec(folder, spec, *, revision=True) -> None`, `spec.revisions(folder) -> list[Path]`, `spec.skeleton(slug, platform="instagram") -> ReelSpec`, `spec.new_reel(root, slug, platform="instagram", force=False) -> Path`, `spec.caption_text(spec) -> str`, `spec.Platform` (Literal), `spec.PLATFORMS`.
  - conftest fixture `studio` → the ensured workspace root `Path` (inside `tmp_path`).

- [ ] **Step 1: Add pydantic**

Run: `cd /home/jp/reelcut-py && uv add "pydantic>=2.9"`
Expected: `pyproject.toml` dependencies now include `pydantic>=2.9`; `uv.lock` updated.

- [ ] **Step 2: Isolate every test from the real workspace and the network**

Append to `tests/conftest.py`:

```python
@pytest.fixture(autouse=True)
def _isolated_studio(tmp_path, monkeypatch):
    """Every test gets its own Reel Studio workspace and no network: nothing touches ~/ReelStudio or posts live."""
    monkeypatch.setenv("REELCUT_HOME", str(tmp_path / "studio-home"))

    def no_network(*args, **kwargs):
        raise AssertionError("tests must not use the network")

    monkeypatch.setattr("urllib.request.urlopen", no_network)


@pytest.fixture
def studio():
    """The test's workspace, with its folders made."""
    from reelcut.studio import workspace

    return workspace.ensure()
```

- [ ] **Step 3: Write the failing tests**

Create `tests/test_studio_spec.py`:

```python
import json
from pathlib import Path

import pytest
from pydantic import ValidationError

from reelcut.studio import workspace
from reelcut.studio.spec import ReelSpec, caption_text, dump_spec, load_spec, new_reel, revisions, save_spec, skeleton

FULL = {
    "version": 1, "title": "Morning routine", "platform": "tiktok", "fps": 30,
    "clips": [
        {"file": "clips/a.mp4", "start": 0.5, "end": 3.0, "speed": 1.0, "zoom": 1.2, "pan_x": 0.0, "pan_y": -0.2,
         "motion": "none", "transition": "dissolve", "transition_seconds": 0.5, "volume": 1.0},
        {"file": "photo.png", "start": 0.0, "end": 2.0, "speed": 1.0, "zoom": 1.0, "pan_x": 0.0, "pan_y": 0.0,
         "motion": "zoom-in", "transition": None, "transition_seconds": 0.5, "volume": 0.0},
    ],
    "overlays": [{"file": "clips/b.mp4", "at": 1.0, "duration": 1.5, "start": 0.0, "x": 0.7, "y": 0.3, "scale": 0.4}],
    "texts": [{"text": "Wait for it", "at": 0.0, "duration": 2.0, "x": 0.5, "y": 0.2, "size": 96, "style": "plain",
               "color": "#FFEE00", "entrance": "pop"}],
    "captions": {"source": "words.json", "style": "highlight", "y": None},
    "music": {"file": "song.m4a", "start": 2.0, "volume": 0.35, "duck": True},
    "look": "punch",
    "post": {"caption": "My routine", "hashtags": ["#morning", "#routine"], "first_comment": None},
}


def test_home_follows_reelcut_home(tmp_path, monkeypatch):
    monkeypatch.setenv("REELCUT_HOME", str(tmp_path / "ws"))
    assert workspace.home() == (tmp_path / "ws").resolve()


def test_home_defaults_to_reelstudio(monkeypatch):
    monkeypatch.delenv("REELCUT_HOME")
    assert workspace.home() == (Path.home() / "ReelStudio").resolve()  # computed only, never created here


def test_tests_never_use_the_real_workspace(studio):
    assert studio != (Path.home() / "ReelStudio").resolve()
    assert "studio-home" in str(studio)


def test_ensure_makes_the_folders(studio):
    for name in ("context", "media", "reels", "performance", ".context"):
        assert (studio / name).is_dir()


@pytest.mark.parametrize("bad", ["", "Has-Caps", "../x", "a/b", "-lead", "x" * 65, None, "sp ace"])
def test_bad_slugs_are_refused(bad):
    with pytest.raises(workspace.WorkspaceError):
        workspace.check_slug(bad)


def test_good_slug():
    assert workspace.check_slug("morning-routine-2") == "morning-routine-2"


def test_media_path_stays_inside_media(studio):
    assert workspace.media_path(studio, "clips/a.mp4") == (studio / "media/clips/a.mp4").resolve()
    for bad in ["../settings.json", "/etc/passwd", "", "clips/../../x"]:
        with pytest.raises(workspace.WorkspaceError):
            workspace.media_path(studio, bad)


def test_atomic_write_sets_mode(tmp_path):
    p = tmp_path / "deep/s.json"
    workspace.atomic_write(p, "{}", mode=0o600)
    assert p.read_text() == "{}"
    assert p.stat().st_mode & 0o777 == 0o600
    assert [x.name for x in p.parent.iterdir()] == ["s.json"]


def test_full_spec_round_trips():
    spec = ReelSpec.model_validate(FULL)
    assert json.loads(dump_spec(spec)) == FULL


@pytest.mark.parametrize("change", [
    {"surprise": 1},
    {"look": "not-a-look"},
    {"platform": "myspace"},
    {"fps": 25},
    {"version": 2},
    {"title": ""},
    {"clips": [{"file": "a.mp4", "start": 2.0, "end": 2.0}]},
    {"clips": [{"file": "a.mp4", "end": 2.0, "transition": "spin"}]},
    {"clips": [{"file": "a.mp4", "end": 2.0, "speed": 5}]},
    {"texts": [{"text": "x", "size": 300}]},
    {"texts": [{"text": "x", "color": "red"}]},
    {"texts": [{"text": "x", "entrance": "explode"}]},
    {"post": {"hashtags": ["two words"]}},
])
def test_bad_specs_are_rejected(change):
    with pytest.raises(ValidationError):
        ReelSpec.model_validate({**FULL, **change})


def test_hashtags_are_normalised():
    spec = ReelSpec.model_validate({**FULL, "post": {"hashtags": ["morning", " #x ", ""]}})
    assert spec.post.hashtags == ["#morning", "#x"]


def test_caption_text():
    spec = ReelSpec.model_validate(FULL)
    assert caption_text(spec) == "My routine\n\n#morning #routine"
    assert caption_text(skeleton("a")) == ""


def test_skeleton_is_valid_and_empty():
    s = skeleton("morning-routine", "youtube")
    assert (s.title, s.platform, s.clips) == ("Morning routine", "youtube", [])


def test_new_reel_refuses_to_overwrite(studio):
    path = new_reel(studio, "demo")
    assert path == studio / "reels/demo/spec.json"
    assert load_spec(path).title == "Demo"
    with pytest.raises(FileExistsError):
        new_reel(studio, "demo")
    new_reel(studio, "demo", "tiktok", force=True)
    assert load_spec(path).platform == "tiktok"
    assert len(revisions(path.parent)) == 1  # the replaced spec was kept


def test_save_keeps_one_revision_per_save(studio):
    folder = studio / "reels/demo"
    folder.mkdir(parents=True)
    first = ReelSpec.model_validate(FULL)
    save_spec(folder, first)
    assert revisions(folder) == []
    save_spec(folder, first.model_copy(update={"title": "Second"}))
    save_spec(folder, first.model_copy(update={"title": "Third"}))
    revs = revisions(folder)
    assert [load_spec(r).title for r in revs] == ["Morning routine", "Second"]
    assert load_spec(folder / "spec.json").title == "Third"


def test_save_refuses_an_invalid_spec_and_keeps_the_file(studio):
    folder = studio / "reels/demo"
    folder.mkdir(parents=True)
    save_spec(folder, ReelSpec.model_validate(FULL))
    before = (folder / "spec.json").read_text()
    with pytest.raises(ValidationError):
        save_spec(folder, ReelSpec.model_validate(FULL).model_copy(update={"fps": 25}))
    assert (folder / "spec.json").read_text() == before


def test_slugs_lists_only_reels_with_a_spec(studio):
    new_reel(studio, "b-reel")
    new_reel(studio, "a-reel")
    (studio / "reels/no-spec").mkdir()
    (studio / "reels/Bad Name").mkdir()
    assert workspace.slugs(studio) == ["a-reel", "b-reel"]
```

- [ ] **Step 4: Run the tests to see them fail**

Run: `uv run pytest tests/test_studio_spec.py -q`
Expected: FAIL with `ModuleNotFoundError: No module named 'reelcut.studio'`.

- [ ] **Step 5: Write the workspace module**

Create `reelcut/studio/__init__.py`:

```python
"""Reel Studio: AI-written reel specs, rendered by the part-1 engine, previewed in a local window."""
```

Create `reelcut/studio/workspace.py`:

```python
"""Where Reel Studio keeps its files: ~/ReelStudio by default, $REELCUT_HOME when set."""

from __future__ import annotations

import os
import re
import tempfile
from pathlib import Path

SLUG = re.compile(r"[a-z0-9][a-z0-9-]{0,63}")
FOLDERS = ("context", "media", "reels", "performance", ".context")


class WorkspaceError(ValueError):
    pass


def home() -> Path:
    env = os.environ.get("REELCUT_HOME")
    return Path(env).expanduser().resolve() if env else (Path.home() / "ReelStudio").resolve()


def ensure(root: Path | None = None) -> Path:
    root = root or home()
    for name in FOLDERS:
        (root / name).mkdir(parents=True, exist_ok=True)
    return root


def check_slug(slug: object) -> str:
    if not isinstance(slug, str) or not SLUG.fullmatch(slug):
        raise WorkspaceError(f"bad reel name {slug!r}: use lowercase letters, digits and dashes (max 64)")
    return slug


def reel_dir(root: Path, slug: str) -> Path:
    return root / "reels" / check_slug(slug)


def slugs(root: Path) -> list[str]:
    base = root / "reels"
    if not base.is_dir():
        return []
    return sorted(p.name for p in base.iterdir() if SLUG.fullmatch(p.name) and (p / "spec.json").is_file())


def media_path(root: Path, rel: str) -> Path:
    """A file under media/, given relative to it. Paths that climb out of media/ are refused."""
    if not isinstance(rel, str) or not rel.strip():
        raise WorkspaceError("media file name is empty")
    base = (root / "media").resolve()
    target = (base / rel).resolve()
    if base not in target.parents:
        raise WorkspaceError(f"{rel!r} is not inside media/")
    return target


def media_rel(root: Path, path: Path) -> str:
    return path.resolve().relative_to((root / "media").resolve()).as_posix()


def atomic_write(path: Path, text: str, mode: int = 0o644) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(text)
            f.flush()
            os.fsync(f.fileno())
        os.chmod(tmp, mode)
        os.replace(tmp, path)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise
```

- [ ] **Step 6: Write the spec module**

Create `reelcut/studio/spec.py`:

```python
"""The reel spec: the JSON file Claude or Codex writes for each reel (reels/<slug>/spec.json).

Deliberately simpler than the engine's project file: times are seconds, media paths are relative
to media/, and every choice is a name from a fixed list. Validation here is per field; the
cross-file checks (files exist, times fit, safe zones) are in lint.py.
"""

from __future__ import annotations

import json
import re
import shutil
import time
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from ..core import constants as C
from .workspace import atomic_write, reel_dir

Platform = Literal["instagram", "facebook", "youtube", "tiktok"]
PLATFORMS: tuple[str, ...] = C.PLATFORMS
Transition = Literal[tuple(C.TRANSITIONS)]  # type: ignore[valid-type]
Motion = Literal[C.MOTIONS]  # type: ignore[valid-type]
TextStyle = Literal[C.TEXT_STYLES]  # type: ignore[valid-type]
Entrance = Literal[C.ANIMATIONS]  # type: ignore[valid-type]
CaptionStyle = Literal[C.CAPTION_STYLES]  # type: ignore[valid-type]
LookName = Literal[tuple(C.FILTERS)]  # type: ignore[valid-type]
COLOR = r"^#[0-9a-fA-F]{6}([0-9a-fA-F]{2})?$"
MIN_SECONDS = C.MIN_CLIP_SECONDS


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class SpecClip(Strict):
    file: str = Field(min_length=1, description="Path relative to media/")
    start: float = Field(0.0, ge=0, description="Source seconds where the clip starts")
    end: float = Field(gt=0, description="Source seconds where the clip ends")
    speed: float = Field(1.0, ge=0.25, le=4.0)
    zoom: float = Field(1.0, ge=1.0, le=3.0)
    pan_x: float = Field(0.0, ge=-1.0, le=1.0)
    pan_y: float = Field(0.0, ge=-1.0, le=1.0)
    motion: Motion = Field("none", description="Photo motion (Ken Burns); photos only")
    transition: Transition | None = Field(None, description="Transition into the next clip")
    transition_seconds: float = Field(C.TRANSITION_DEFAULT_SECONDS, ge=C.TRANSITION_MIN_SECONDS,
                                      le=C.TRANSITION_MAX_SECONDS)
    volume: float = Field(1.0, ge=0.0, le=1.0, description="0 mutes the clip; above 0 plays at full volume")

    @model_validator(mode="after")
    def _times(self) -> SpecClip:
        if self.end - self.start < MIN_SECONDS - 1e-9:
            raise ValueError(f"end must be at least {MIN_SECONDS:.3f} s after start")
        return self


class SpecOverlay(Strict):
    file: str = Field(min_length=1, description="Path relative to media/ (video or image)")
    at: float = Field(ge=0, description="Reel seconds when it appears")
    duration: float = Field(ge=MIN_SECONDS)
    start: float = Field(0.0, ge=0, description="Source seconds to start from (videos)")
    x: float = Field(0.5, ge=0, le=1)
    y: float = Field(0.5, ge=0, le=1)
    scale: float = Field(0.4, ge=0.1, le=1.0)


class SpecText(Strict):
    text: str = Field(min_length=1)
    at: float = Field(0.0, ge=0)
    duration: float = Field(3.0, ge=MIN_SECONDS)
    x: float = Field(0.5, ge=0, le=1)
    y: float = Field(0.2, ge=0, le=1)
    size: int = Field(96, ge=40, le=200)
    style: TextStyle = "plain"
    color: str | None = Field(None, pattern=COLOR)
    entrance: Entrance = "pop"


class SpecCaptions(Strict):
    source: Literal["words.json", "none"] = "none"
    style: CaptionStyle = "highlight"
    y: float | None = Field(None, ge=0, le=1, description="null = the platform's caption home")


class SpecMusic(Strict):
    file: str = Field(min_length=1)
    start: float = Field(0.0, ge=0, description="Song seconds to start from")
    volume: float = Field(0.35, ge=0, le=2)
    duck: bool = True


class SpecPost(Strict):
    caption: str = ""
    hashtags: list[str] = Field(default_factory=list)
    first_comment: str | None = None

    @field_validator("hashtags")
    @classmethod
    def _tags(cls, tags: list[str]) -> list[str]:
        out = []
        for tag in tags:
            tag = tag.strip()
            if not tag:
                continue
            tag = tag if tag.startswith("#") else "#" + tag
            if not re.fullmatch(r"#[^\s#]+", tag):
                raise ValueError(f"hashtag {tag!r} must be one word")
            out.append(tag)
        return out


class ReelSpec(Strict):
    version: Literal[1] = 1
    title: str = Field(min_length=1, max_length=100)
    platform: Platform = "instagram"
    fps: Literal[30, 60] = 30
    clips: list[SpecClip] = Field(default_factory=list)
    overlays: list[SpecOverlay] = Field(default_factory=list)
    texts: list[SpecText] = Field(default_factory=list)
    captions: SpecCaptions = Field(default_factory=SpecCaptions)
    music: SpecMusic | None = None
    look: LookName | None = None
    post: SpecPost = Field(default_factory=SpecPost)


def load_spec(path: Path) -> ReelSpec:
    return ReelSpec.model_validate_json(Path(path).read_text(encoding="utf-8"))


def dump_spec(spec: ReelSpec) -> str:
    return json.dumps(spec.model_dump(mode="json"), indent=2, ensure_ascii=False) + "\n"


def save_spec(folder: Path, spec: ReelSpec, *, revision: bool = True) -> None:
    """Writes spec.json atomically; the previous version is copied to revisions/ first."""
    spec = ReelSpec.model_validate(spec.model_dump())  # re-validate before touching disk
    path = folder / "spec.json"
    if revision and path.exists():
        rev = folder / "revisions"
        rev.mkdir(parents=True, exist_ok=True)
        shutil.copy2(path, rev / f"{time.strftime('%Y%m%d-%H%M%S')}-{time.time_ns() % 1_000_000_000:09d}.json")
    atomic_write(path, dump_spec(spec))


def revisions(folder: Path) -> list[Path]:
    rev = folder / "revisions"
    return sorted(rev.glob("*.json")) if rev.is_dir() else []


def skeleton(slug: str, platform: str = "instagram") -> ReelSpec:
    return ReelSpec(title=slug.replace("-", " ").capitalize(), platform=platform)


def new_reel(root: Path, slug: str, platform: str = "instagram", force: bool = False) -> Path:
    folder = reel_dir(root, slug)
    if (folder / "spec.json").exists() and not force:
        raise FileExistsError(f"reel {slug} already exists (use --force to replace it)")
    folder.mkdir(parents=True, exist_ok=True)
    save_spec(folder, skeleton(slug, platform))
    return folder / "spec.json"


def caption_text(spec: ReelSpec) -> str:
    tags = " ".join(spec.post.hashtags)
    return spec.post.caption.strip() + (("\n\n" + tags) if tags else "")
```

- [ ] **Step 7: Run the tests to see them pass**

Run: `uv run pytest tests/test_studio_spec.py -q`
Expected: all PASS.

- [ ] **Step 8: Make sure nothing else broke**

Run: `uv run pytest -m "not slow" -q`
Expected: all PASS.

- [ ] **Step 9: Commit**

```bash
git add pyproject.toml uv.lock reelcut/studio tests/conftest.py tests/test_studio_spec.py
git commit -m "Reel Studio: workspace folders and the AI-written reel spec, with revisions on every save" -m "Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```

---

### Task 2: Spec → engine Project converter

**Files:**
- Create: `reelcut/studio/probecache.py`, `reelcut/studio/convert.py`
- Test: `tests/test_studio_convert.py`

**Interfaces:**
- Consumes: `spec.ReelSpec`, `workspace.media_path`, `workspace.reel_dir`, `reelcut.media.probe/MediaInfo/MediaError`, `reelcut.core.model` (Project, Track, Clip, Placement, Text, Captions, Word, Music, Look, Post), `reelcut.core.importer._caption_home`.
- Produces:
  - `probecache.cached_probe(path: str) -> MediaInfo` (raises `MediaError` when missing).
  - `convert.Probe = Callable[[str], MediaInfo]`, `convert.ConvertError(ValueError)`, `convert.load_words(folder: Path) -> list[Word]`, `convert.to_project(spec, root, slug, *, probe=None) -> Project` (probe `None` → `cached_probe`). Raises `core.model.ValidationError` when the engine rejects a value, `MediaError` for unreadable media, `ConvertError` for media without a picture or bad words.json.
  - words.json format (used by Task 8): `{"version": 1, "words": [{"text": str, "start": float, "end": float}]}` in reel seconds.

- [ ] **Step 1: Write the failing tests**

Create `tests/test_studio_convert.py`:

```python
import json
import os

import pytest

from reelcut.core import projectfile
from reelcut.core.importer import _caption_home
from reelcut.core.model import ValidationError, to_dict
from reelcut.media import MediaInfo
from reelcut.studio.convert import ConvertError, load_words, to_project
from reelcut.studio.spec import ReelSpec

INFOS = {
    "a.mp4": dict(duration=10.0, width=1920, height=1080, has_video=True, has_audio=True, still=False),
    "b.mp4": dict(duration=4.0, width=1080, height=1920, has_video=True, has_audio=False, still=False),
    "photo.png": dict(duration=0.04, width=1200, height=1600, has_video=True, has_audio=False, still=True),
    "song.m4a": dict(duration=30.0, width=0, height=0, has_video=False, has_audio=True, still=False),
}


def probe(path):
    return MediaInfo(path=path, video_codec="h264", audio_codec="aac", sample_rate=48000, channels=2,
                     **INFOS[os.path.basename(path)])


SPEC = {
    "title": "Demo", "platform": "tiktok",
    "clips": [
        {"file": "clips/a.mp4", "start": 0.5, "end": 3.0, "zoom": 1.2, "pan_y": -0.2, "transition": "dissolve"},
        {"file": "photo.png", "end": 2.0, "motion": "zoom-in"},
    ],
    "overlays": [{"file": "clips/b.mp4", "at": 1.0, "duration": 1.5, "x": 0.7, "y": 0.3, "scale": 0.4}],
    "texts": [{"text": "Wait for it", "at": 0.0, "duration": 2.0, "color": "#ffee00"}],
    "captions": {"source": "words.json"},
    "music": {"file": "song.m4a", "start": 2.0, "volume": 0.5},
    "look": "punch",
    "post": {"caption": "My routine", "hashtags": ["morning", "routine"]},
}


def words_file(studio, words=None):
    folder = studio / "reels/demo"
    folder.mkdir(parents=True, exist_ok=True)
    words = words if words is not None else [{"text": "hello", "start": 0.2, "end": 0.6}]
    (folder / "words.json").write_text(json.dumps({"version": 1, "words": words}))


def convert(studio, **change):
    return to_project(ReelSpec.model_validate({**SPEC, **change}), studio, "demo", probe=probe)


def test_main_clips(studio):
    words_file(studio)
    p = convert(studio)
    a, photo = p.clips
    assert a.path == str((studio / "media/clips/a.mp4").resolve())
    assert (a.in_, a.out, a.zoom, a.pan_y, a.transition, a.audio) == (0.5, 3.0, 1.2, -0.2, "dissolve", True)
    assert (a.width, a.height, a.source_duration, a.still) == (1920, 1080, 10.0, False)
    assert (photo.still, photo.audio, photo.source_duration, photo.motion) == (True, False, 30.0, "zoom-in")
    assert [c.id for c in p.clips] == ["clip_0", "clip_1"]
    assert p.tracks[0].id == "trk_main"


def test_overlay_goes_on_an_overlay_track(studio):
    words_file(studio)
    p = convert(studio)
    (ovl,) = p.overlay_clips()
    assert (ovl.id, p.tracks[1].id, ovl.audio) == ("ovl_0", "trk_ov0", False)
    assert (ovl.in_, ovl.out) == (0.0, 1.5)
    assert (ovl.place.start, ovl.place.x, ovl.place.y, ovl.place.scale) == (1.0, 0.7, 0.3, 0.4)


def test_overlapping_overlays_get_their_own_tracks(studio):
    words_file(studio)
    overlays = [{"file": "clips/b.mp4", "at": 0.0, "duration": 1.0},
                {"file": "clips/b.mp4", "at": 0.5, "duration": 1.0},
                {"file": "photo.png", "at": 1.0, "duration": 1.0}]
    p = convert(studio, overlays=overlays)
    assert [[c.id for c in t.items] for t in p.tracks[1:]] == [["ovl_0", "ovl_2"], ["ovl_1"]]


def test_texts(studio):
    words_file(studio)
    (t,) = convert(studio).texts
    assert (t.text, t.start, t.end, t.fill, t.animation, t.style, t.id) == (
        "Wait for it", 0.0, 2.0, "#FFEE00", "pop", "plain", "txt_0")


def test_captions_come_from_words_json_at_the_platform_home(studio):
    words_file(studio)
    c = convert(studio).captions
    assert [(w.text, w.start, w.end) for w in c.words] == [("hello", 0.2, 0.6)]
    assert (c.x, c.y) == _caption_home("tiktok")
    assert c.auto is True
    moved = convert(studio, captions={"source": "words.json", "y": 0.6, "style": "box"}).captions
    assert (moved.y, moved.auto, moved.style) == (0.6, False, "box")


def test_no_captions(studio):
    assert convert(studio, captions={"source": "none"}).captions.words == []


def test_music_look_post(studio):
    words_file(studio)
    p = convert(studio)
    assert p.music.path == str((studio / "media/song.m4a").resolve())
    assert (p.music.offset, p.music.volume, p.music.duck) == (2.0, 0.5, True)
    assert p.look.filter == "punch"
    assert (p.post.caption, p.post.hashtags, p.post.platform) == ("My routine", "#morning #routine", "tiktok")
    assert convert(studio, music=None, look=None).music.path is None


def test_volume_zero_mutes(studio):
    words_file(studio)
    p = convert(studio, clips=[{"file": "clips/a.mp4", "end": 2.0, "volume": 0}])
    assert p.clips[0].audio is False


def test_converting_twice_is_identical(studio):
    words_file(studio)
    assert to_dict(convert(studio)) == to_dict(convert(studio))


def test_result_is_a_valid_engine_project(studio, tmp_path):
    words_file(studio)
    projectfile.save(convert(studio), tmp_path / "p.reel")  # save() validates
    assert len(projectfile.load(tmp_path / "p.reel").clips) == 2


def test_engine_rules_surface_as_validation_errors(studio):
    words_file(studio)
    with pytest.raises(ValidationError, match="speed"):
        convert(studio, clips=[{"file": "photo.png", "end": 2.0, "speed": 2.0}])


def test_audio_only_media_is_not_a_clip(studio):
    with pytest.raises(ConvertError, match="no picture"):
        convert(studio, clips=[{"file": "song.m4a", "end": 2.0}], captions={"source": "none"})


def test_bad_words_json(studio):
    words_file(studio, words=[{"text": "x"}])
    with pytest.raises(ConvertError, match="malformed"):
        convert(studio)
    (studio / "reels/demo/words.json").write_text("not json")
    with pytest.raises(ConvertError, match="readable JSON"):
        load_words(studio / "reels/demo")


def test_missing_words_json_means_no_words(studio):
    assert load_words(studio / "reels/nothing-here") == []
```

- [ ] **Step 2: Run the tests to see them fail**

Run: `uv run pytest tests/test_studio_convert.py -q`
Expected: FAIL with `ModuleNotFoundError: No module named 'reelcut.studio.convert'`.

- [ ] **Step 3: Write the probe cache**

Create `reelcut/studio/probecache.py`:

```python
"""ffprobe results, remembered per file version, so the window can lint every reel on each refresh."""

from __future__ import annotations

import os
import threading

from ..media import MediaError, MediaInfo, probe

_cache: dict[str, tuple[int, int, MediaInfo]] = {}
_lock = threading.Lock()


def cached_probe(path: str) -> MediaInfo:
    try:
        st = os.stat(path)
    except OSError:
        raise MediaError(f"{path} is missing") from None
    with _lock:
        hit = _cache.get(path)
        if hit and hit[0] == st.st_mtime_ns and hit[1] == st.st_size:
            return hit[2]
    info = probe(path)  # ffprobe has its own 30 s timeout
    with _lock:
        _cache[path] = (st.st_mtime_ns, st.st_size, info)
    return info
```

- [ ] **Step 4: Write the converter**

Create `reelcut/studio/convert.py`:

```python
"""Turns a ReelSpec into the engine's Project, ready for export.export / export.render_frame.

Ids come from positions (trk_main, trk_ov0, clip_0, ovl_0, txt_0), so converting the same spec twice
gives the same project. Media paths come out absolute. The engine's own validation runs last, so
anything it would refuse is reported here with its field path.
"""

from __future__ import annotations

import json
from collections.abc import Callable
from pathlib import Path

from ..core import constants as C
from ..core.importer import _caption_home
from ..core.model import Captions, Clip, Look, Music, Placement, Post, Project, Text, Track, Word
from ..media import MediaInfo
from .probecache import cached_probe
from .spec import ReelSpec
from .workspace import media_path, reel_dir

Probe = Callable[[str], MediaInfo]
_GAP = 1e-6  # the engine's own overlap tolerance


class ConvertError(ValueError):
    pass


def load_words(folder: Path) -> list[Word]:
    path = folder / "words.json"
    if not path.is_file():
        return []
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as e:
        raise ConvertError(f"{path} is not readable JSON ({e})") from None
    words = data.get("words") if isinstance(data, dict) else None
    if not isinstance(words, list):
        raise ConvertError(f"{path} has no word list")
    out = []
    for w in words:
        try:
            out.append(Word(str(w["text"]), float(w["start"]), float(w["end"])))
        except (KeyError, TypeError, ValueError):
            raise ConvertError(f"{path} has a malformed word: {w!r}") from None
    return out


def _source(root: Path, rel: str, probe: Probe) -> MediaInfo:
    info = probe(str(media_path(root, rel)))
    if not info.has_video:
        raise ConvertError(f"media/{rel} has no picture")
    return info


def _clip(info: MediaInfo, start: float, end: float, audio: bool, clip_id: str) -> Clip:
    if info.still:
        return Clip(info.path, in_=start, out=end, still=True, audio=False, source_duration=C.MAX_PHOTO_SECONDS,
                    width=info.width, height=info.height, id=clip_id)
    return Clip(info.path, in_=start, out=end, source_duration=info.duration, audio=audio and info.has_audio,
                width=info.width, height=info.height, id=clip_id)


def to_project(spec: ReelSpec, root: Path, slug: str, *, probe: Probe | None = None) -> Project:
    probe = probe or cached_probe
    folder = reel_dir(root, slug)
    project = Project(fps=spec.fps)
    project.tracks[0].id = "trk_main"
    for i, c in enumerate(spec.clips):
        clip = _clip(_source(root, c.file, probe), c.start, c.end, c.volume > 0, f"clip_{i}")
        clip.speed, clip.zoom, clip.pan_x, clip.pan_y = c.speed, c.zoom, c.pan_x, c.pan_y
        clip.motion, clip.transition, clip.transition_seconds = c.motion, c.transition, c.transition_seconds
        project.clips.append(clip)

    overlay_tracks: list[Track] = []
    for i, o in enumerate(spec.overlays):
        info = _source(root, o.file, probe)
        start = 0.0 if info.still else o.start
        clip = _clip(info, start, start + o.duration, False, f"ovl_{i}")
        clip.place = Placement(start=o.at, scale=o.scale, x=o.x, y=o.y)
        end = o.at + o.duration
        home = next((t for t in overlay_tracks
                     if all(end <= x.place.start + _GAP or o.at >= x.place.start + x.duration - _GAP for x in t.items)),
                    None)
        if home is None:
            home = Track(kind="overlay", id=f"trk_ov{len(overlay_tracks)}")
            overlay_tracks.append(home)
        home.items.append(clip)
    project.tracks.extend(overlay_tracks)

    project.texts = [
        Text(text=t.text, start=t.at, end=t.at + t.duration, x=t.x, y=t.y, size=t.size, animation=t.entrance,
             style=t.style, fill=t.color.upper() if t.color else None, id=f"txt_{i}")
        for i, t in enumerate(spec.texts)
    ]
    x_home, y_home = _caption_home(spec.platform)
    words = load_words(folder) if spec.captions.source == "words.json" else []
    project.captions = Captions(words=words, style=spec.captions.style, x=x_home,
                                y=y_home if spec.captions.y is None else spec.captions.y,
                                auto=spec.captions.y is None)
    if spec.music is not None:
        project.music = Music(path=str(media_path(root, spec.music.file)), volume=spec.music.volume,
                              offset=spec.music.start, duck=spec.music.duck)
    project.look = Look(filter=spec.look)
    project.post = Post(caption=spec.post.caption, hashtags=" ".join(spec.post.hashtags), platform=spec.platform)
    project.validate()
    return project
```

- [ ] **Step 5: Run the tests to see them pass**

Run: `uv run pytest tests/test_studio_convert.py -q`
Expected: all PASS.

- [ ] **Step 6: Commit**

```bash
git add reelcut/studio/probecache.py reelcut/studio/convert.py tests/test_studio_convert.py
git commit -m "Reel Studio: turn a reel spec into an engine project with stable ids and absolute paths" -m "Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```

---

### Task 3: Lint

**Files:**
- Create: `reelcut/studio/lint.py`
- Test: `tests/test_studio_lint.py`

**Interfaces:**
- Consumes: `convert.to_project/Probe/ConvertError`, `probecache.cached_probe`, `spec.ReelSpec/caption_text`, `workspace.media_path/reel_dir/WorkspaceError`, `core.timeline.duration`, `core.importer._SAFE_ZONES`, `core.model.ValidationError`.
- Produces:
  - `lint.Issue(level: "error"|"warning", where: str, message: str)` with `__str__` → `"where: message"` and `as_dict()`.
  - `lint.lint(spec, root, slug, *, probe=None) -> list[Issue]`, `lint.has_errors(issues) -> bool`.
  - `lint.safe_zone(platform) -> tuple[int, int, int, int]` (left, top, right, bottom in px of 1080×1920).
  - Constants `MAX_SECONDS`, `CAPTION_LIMIT`, `HASHTAG_LIMIT`, `SAFE_TOP` (used by the context pack).

- [ ] **Step 1: Write the failing tests**

Create `tests/test_studio_lint.py`:

```python
import json
import os

import pytest

from reelcut.media import MediaInfo
from reelcut.studio.lint import Issue, has_errors, lint, safe_zone
from reelcut.studio.spec import ReelSpec

INFOS = {
    "a.mp4": dict(duration=10.0, width=1920, height=1080, has_video=True, has_audio=True, still=False),
    "b.mp4": dict(duration=4.0, width=1080, height=1920, has_video=True, has_audio=False, still=False),
    "long.mp4": dict(duration=200.0, width=1080, height=1920, has_video=True, has_audio=True, still=False),
    "photo.png": dict(duration=0.04, width=1200, height=1600, has_video=True, has_audio=False, still=True),
    "song.m4a": dict(duration=30.0, width=0, height=0, has_video=False, has_audio=True, still=False),
}


def probe(path):
    return MediaInfo(path=path, video_codec="h264", audio_codec="aac", sample_rate=48000, channels=2,
                     **INFOS[os.path.basename(path)])


@pytest.fixture
def ws(studio):
    for name in INFOS:
        (studio / "media" / name).write_bytes(b"x")
    (studio / "reels/demo").mkdir(parents=True)
    return studio


CLEAN = {
    "title": "Demo", "platform": "instagram",
    "clips": [{"file": "a.mp4", "end": 3.0}, {"file": "b.mp4", "end": 3.0}],
    "texts": [{"text": "Hook", "at": 0.0, "duration": 2.0, "y": 0.2, "size": 80}],
    "post": {"caption": "hi", "hashtags": ["#a"]},
}


def run(ws, **change):
    return lint(ReelSpec.model_validate({**CLEAN, **change}), ws, "demo", probe=probe)


def wheres(issues, level):
    return [i.where for i in issues if i.level == level]


def test_clean_spec_has_no_issues(ws):
    assert run(ws) == []


def test_empty_reel(ws):
    issues = run(ws, clips=[], texts=[])
    assert "clips" in wheres(issues, "error") and has_errors(issues)


def test_missing_file(ws):
    issues = run(ws, clips=[{"file": "nope.mp4", "end": 1.0}])
    assert wheres(issues, "error")[0] == "clips[0].file"


def test_file_outside_media(ws):
    issues = run(ws, clips=[{"file": "../settings.json", "end": 1.0}])
    assert "not inside media" in str(issues[0])


def test_end_past_the_source(ws):
    assert "clips[0].end" in wheres(run(ws, clips=[{"file": "b.mp4", "end": 5.0}]), "error")


def test_too_long_for_the_platform(ws):
    issues = run(ws, platform="facebook", clips=[{"file": "long.mp4", "end": 100.0}])
    assert any("facebook allows 90" in i.message for i in issues if i.level == "error")


def test_very_short_reel_warns(ws):
    issues = run(ws, clips=[{"file": "a.mp4", "end": 1.0}], texts=[])
    assert wheres(issues, "warning") == ["clips"]


def test_text_outside_the_safe_zone_is_an_error(ws):
    issues = run(ws, texts=[{"text": "Low", "y": 0.95}])
    assert "texts[0].y" in wheres(issues, "error")


def test_text_that_may_spill_is_a_warning(ws):
    issues = run(ws, texts=[{"text": "x" * 40, "size": 120}])
    assert wheres(issues, "warning") == ["texts[0]"]


def test_text_after_the_end(ws):
    issues = run(ws, texts=[{"text": "Late", "at": 9.0}])
    assert "texts[0].at" in wheres(issues, "error")


def test_caption_too_long(ws):
    issues = run(ws, platform="tiktok", post={"caption": "x" * 2300})
    assert "post.caption" in wheres(issues, "error")


def test_too_many_instagram_hashtags(ws):
    issues = run(ws, post={"caption": "hi", "hashtags": [f"t{i}" for i in range(31)]})
    assert "post.hashtags" in wheres(issues, "error")


def test_too_many_youtube_hashtags_warns(ws):
    issues = run(ws, platform="youtube", post={"caption": "hi", "hashtags": [f"t{i}" for i in range(16)]})
    assert "post.hashtags" in wheres(issues, "warning")


def test_partial_volume_warns(ws):
    issues = run(ws, clips=[{"file": "a.mp4", "end": 3.0, "volume": 0.5}])
    assert wheres(issues, "warning") == ["clips[0].volume"]


def test_missing_words_json(ws):
    issues = run(ws, captions={"source": "words.json"})
    assert any("reelcut transcribe demo" in i.message for i in issues if i.level == "error")
    (ws / "reels/demo/words.json").write_text(json.dumps({"version": 1, "words": []}))
    assert run(ws, captions={"source": "words.json"}) == []


def test_captions_outside_the_safe_zone(ws):
    (ws / "reels/demo/words.json").write_text(json.dumps({"version": 1, "words": []}))
    assert "captions.y" in wheres(run(ws, captions={"source": "words.json", "y": 0.95}), "error")


def test_music_checks(ws):
    assert "music.file" in wheres(run(ws, music={"file": "b.mp4"}), "error")  # no sound in it
    assert "music.start" in wheres(run(ws, music={"file": "song.m4a", "start": 40}), "error")
    assert run(ws, music={"file": "song.m4a"}) == []


def test_engine_rules_surface(ws):
    issues = run(ws, clips=[{"file": "photo.png", "end": 2.0, "speed": 2.0}])
    assert any("speed" in str(i) for i in issues if i.level == "error")


def test_last_transition_warns(ws):
    issues = run(ws, clips=[{"file": "a.mp4", "end": 3.0, "transition": "flash"}])
    assert wheres(issues, "warning") == ["clips[0].transition"]


def test_motion_on_video_warns(ws):
    issues = run(ws, clips=[{"file": "a.mp4", "end": 3.0, "motion": "zoom-in"}])
    assert wheres(issues, "warning") == ["clips[0].motion"]


def test_no_caption_warns(ws):
    assert wheres(run(ws, post={"caption": ""}), "warning") == ["post.caption"]


def test_issue_text_and_dict():
    i = Issue("error", "clips[0].end", "too late")
    assert str(i) == "clips[0].end: too late"
    assert i.as_dict() == {"level": "error", "where": "clips[0].end", "message": "too late"}


def test_safe_zone():
    assert safe_zone("instagram") == (40, 220, 950, 1500)
```

- [ ] **Step 2: Run the tests to see them fail**

Run: `uv run pytest tests/test_studio_lint.py -q`
Expected: FAIL with `ModuleNotFoundError: No module named 'reelcut.studio.lint'`.

- [ ] **Step 3: Write lint**

Create `reelcut/studio/lint.py`:

```python
"""Checks a reel before rendering. Errors block the render; warnings show in the window."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from ..core import constants as C
from ..core import timeline
from ..core.importer import _SAFE_ZONES
from ..core.model import ValidationError as ProjectError
from ..media import MediaError, MediaInfo
from .convert import ConvertError, Probe, to_project
from .probecache import cached_probe
from .spec import ReelSpec, caption_text
from .workspace import WorkspaceError, media_path, reel_dir

MAX_SECONDS = {"instagram": 180.0, "facebook": 90.0, "youtube": 180.0, "tiktok": 600.0}
MIN_SECONDS = 3.0
CAPTION_LIMIT = {"instagram": 2200, "facebook": 5000, "youtube": 5000, "tiktok": 2200}
HASHTAG_LIMIT = {"instagram": ("error", 30), "youtube": ("warning", 15)}
SAFE_TOP = 220  # px kept clear of the status bar and top tabs on every platform
CHAR_WIDTH = 0.55  # average glyph width as a fraction of the font size
LINE_HEIGHT = 1.25


@dataclass(frozen=True)
class Issue:
    level: Literal["error", "warning"]
    where: str
    message: str

    def __str__(self) -> str:
        return f"{self.where}: {self.message}"

    def as_dict(self) -> dict[str, str]:
        return {"level": self.level, "where": self.where, "message": self.message}


def has_errors(issues: list[Issue]) -> bool:
    return any(i.level == "error" for i in issues)


def safe_zone(platform: str) -> tuple[int, int, int, int]:
    left, right, bottom = _SAFE_ZONES[platform]
    return left, SAFE_TOP, right, bottom


def lint(spec: ReelSpec, root: Path, slug: str, *, probe: Probe | None = None) -> list[Issue]:
    probe = probe or cached_probe
    issues: list[Issue] = []

    def err(where: str, message: str) -> None:
        issues.append(Issue("error", where, message))

    def warn(where: str, message: str) -> None:
        issues.append(Issue("warning", where, message))

    def media(where: str, rel: str) -> MediaInfo | None:
        try:
            path = media_path(root, rel)
        except WorkspaceError as e:
            err(where, str(e))
            return None
        if not path.is_file():
            err(where, f"media/{rel} doesn't exist")
            return None
        try:
            return probe(str(path))
        except MediaError as e:
            err(where, str(e))
            return None

    if not spec.clips:
        err("clips", "the reel has no clips")
    for i, c in enumerate(spec.clips):
        w = f"clips[{i}]"
        info = media(f"{w}.file", c.file)
        if info is None:
            continue
        if not info.has_video:
            err(f"{w}.file", f"media/{c.file} has no picture")
            continue
        if info.still:
            if c.end - c.start > C.MAX_PHOTO_SECONDS:
                err(f"{w}.end", f"a photo shows for at most {C.MAX_PHOTO_SECONDS:g} s")
        else:
            if c.end > info.duration + 0.05:
                err(f"{w}.end", f"is past the end of media/{c.file} ({info.duration:.2f} s)")
            if c.motion != "none":
                warn(f"{w}.motion", "photo motion only moves photos; it is ignored on video")
        if 0 < c.volume < 1:
            warn(f"{w}.volume", "partial volume isn't supported yet: the clip plays at full volume")
    if spec.clips and spec.clips[-1].transition:
        warn(f"clips[{len(spec.clips) - 1}].transition", "the last clip has no next clip, so its transition is ignored")

    for i, o in enumerate(spec.overlays):
        w = f"overlays[{i}]"
        info = media(f"{w}.file", o.file)
        if info is None:
            continue
        if not info.has_video:
            err(f"{w}.file", f"media/{o.file} has no picture")
        elif not info.still and o.start + o.duration > info.duration + 0.05:
            err(f"{w}.duration", f"runs past the end of media/{o.file} ({info.duration:.2f} s)")

    if spec.music is not None:
        info = media("music.file", spec.music.file)
        if info is not None and not info.has_audio:
            err("music.file", f"media/{spec.music.file} has no sound")
        elif info is not None and spec.music.start >= info.duration:
            err("music.start", f"is past the end of the song ({info.duration:.2f} s)")

    if spec.captions.source == "words.json" and not (reel_dir(root, slug) / "words.json").is_file():
        err("captions.source", f"there is no words.json yet: run `reelcut transcribe {slug}`")

    total: float | None = None
    if not has_errors(issues):
        try:
            total = timeline.duration(to_project(spec, root, slug, probe=probe))
        except ProjectError as e:
            err(e.path, e.message)
        except (ConvertError, MediaError, WorkspaceError) as e:
            err("spec", str(e))
    if total is None:
        total = sum((c.end - c.start) / c.speed for c in spec.clips)
    limit = MAX_SECONDS[spec.platform]
    if total > limit:
        err("clips", f"the reel is {total:.1f} s; {spec.platform} allows {limit:g} s")
    elif spec.clips and total < MIN_SECONDS:
        warn("clips", f"the reel is only {total:.1f} s long")

    left, top, right, bottom = safe_zone(spec.platform)
    for i, t in enumerate(spec.texts):
        w = f"texts[{i}]"
        if t.at >= total:
            err(f"{w}.at", f"starts at {t.at:g} s, after the reel ends ({total:.2f} s)")
        elif t.at + t.duration > total + 0.05:
            warn(f"{w}.duration", f"runs past the end of the reel ({total:.2f} s)")
        cx, cy = t.x * C.WIDTH, t.y * C.HEIGHT
        if not top <= cy <= bottom:
            err(f"{w}.y", f"is outside the {spec.platform} safe zone")
        elif not left <= cx <= right:
            err(f"{w}.x", f"is outside the {spec.platform} safe zone")
        else:
            lines = t.text.split("\n")
            half_w = max(len(line) for line in lines) * t.size * CHAR_WIDTH / 2
            half_h = len(lines) * t.size * LINE_HEIGHT / 2
            if cx - half_w < left or cx + half_w > right or cy - half_h < top or cy + half_h > bottom:
                warn(w, f"may run outside the {spec.platform} safe zone: shorten it, make it smaller or move it")
    if spec.captions.source == "words.json" and spec.captions.y is not None:
        if not top <= spec.captions.y * C.HEIGHT <= bottom:
            err("captions.y", f"captions sit outside the {spec.platform} safe zone")

    text = caption_text(spec)
    cap_limit = CAPTION_LIMIT[spec.platform]
    if len(text) > cap_limit:
        err("post.caption", f"caption and hashtags are {len(text)} characters; {spec.platform} allows {cap_limit}")
    if spec.platform in HASHTAG_LIMIT:
        level, most = HASHTAG_LIMIT[spec.platform]
        if len(spec.post.hashtags) > most:
            issues.append(Issue(level, "post.hashtags",
                                f"{len(spec.post.hashtags)} hashtags; {spec.platform} wants at most {most}"))
    if not spec.post.caption.strip():
        warn("post.caption", "there is no caption yet")
    return issues
```

- [ ] **Step 4: Run the tests to see them pass**

Run: `uv run pytest tests/test_studio_lint.py -q`
Expected: all PASS.

- [ ] **Step 5: Commit**

```bash
git add reelcut/studio/lint.py tests/test_studio_lint.py
git commit -m "Reel Studio: lint reels for missing files, times, platform length, safe zones and caption limits" -m "Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```

---
### Task 4: Engine — export at a smaller width for draft renders

The one engine change. Justification: a draft render must be fast (540×960) and still go through the same graph as the final, so it can't be a separate downscale pass. The change is additive: the default stays 1080 wide and every existing call is unchanged.

**Files:**
- Modify: `reelcut/core/render/graph.py` (`Assets`, `export_args`)
- Modify: `reelcut/export.py` (`export`, `_verify`)
- Modify: `tests/test_export.py` (two `_verify` stubs take any arguments; new tests)
- Modify: `tests/test_render_graph.py` (new tests)

**Interfaces:**
- Produces: `graph.Assets.width: int = 1080`; `export.export(project, output, *, ..., width: int = C.WIDTH)` — `width` must be even and 180..1080, else `ExportError`; output is `width × round(width·16/9)` (540 → 960); `export._verify(output, total, width=C.WIDTH)`.

- [ ] **Step 1: Write the failing tests**

Append to `tests/test_render_graph.py`:

```python
def test_export_args_full_size_has_no_extra_scale():
    args = graph.export_args(project(), graph.Assets(output="/out.mp4", encoder="libx264"))
    assert ":-2[vout]" not in fc(args)
    assert args[args.index("-preset") + 1] == "medium"
    assert args[args.index("-crf") + 1] == "17"


def test_export_args_draft_width_scales_and_encodes_fast():
    args = graph.export_args(project(), graph.Assets(output="/out.mp4", encoder="libx264", width=540))
    assert ",scale=540:-2[vout]" in fc(args)
    assert args[args.index("-preset") + 1] == "veryfast"
    assert args[args.index("-crf") + 1] == "23"
```

Append to `tests/test_export.py`:

```python
@pytest.mark.parametrize("width", [541, 100, 2160, 0])
def test_bad_export_width_is_an_export_error(tmp_path, width):
    with pytest.raises(ExportError, match="width"):
        export(Project(), tmp_path / "o.mp4", width=width)


@pytest.mark.slow
def test_draft_width_export(media, tmp_path):
    p = base_project(media)
    result = export(p, tmp_path / "draft.mp4", width=540)
    info = probe(result.output)
    assert (info.width, info.height) == (540, 960)
    assert info.duration == pytest.approx(timeline.duration(p), abs=0.15)
```

In `tests/test_export.py`, change both stubs `monkeypatch.setattr("reelcut.export._verify", lambda path, total: None)` (in `test_hanging...`/the NVENC-hang test near line 207 and in `test_unrelated_part_named_file_survives_an_export` near line 258) to:

```python
    monkeypatch.setattr("reelcut.export._verify", lambda *args: None)
```

- [ ] **Step 2: Run them to see them fail**

Run: `uv run pytest tests/test_render_graph.py tests/test_export.py -m "not slow" -q`
Expected: FAIL (`Assets.__init__() got an unexpected keyword argument 'width'`, `export() got an unexpected keyword argument 'width'`).

- [ ] **Step 3: Add the width to the graph**

In `reelcut/core/render/graph.py`, add the field at the end of `Assets`:

```python
    masks: dict[str, str] = field(default_factory=dict)
    width: int = W  # output width; below W the picture is scaled down at the end (draft renders)
```

In `export_args`, replace the line `    graph.append(_video_finish(project, assets, texts))` with:

```python
    finish = _video_finish(project, assets, texts)
    if assets.width != W:
        finish = finish[: finish.rindex("[vout]")] + f",scale={assets.width}:-2[vout]"
    graph.append(finish)
```

and replace

```python
    else:
        args += ["-c:v", assets.encoder, "-preset", "medium", "-crf", "17"]
```

with

```python
    else:
        draft = assets.width != W
        args += ["-c:v", assets.encoder, "-preset", "veryfast" if draft else "medium", "-crf", "23" if draft else "17"]
```

- [ ] **Step 4: Add the width to export**

In `reelcut/export.py`, change the `export` signature and body start:

```python
def export(project: Project, output, *, accent: str = C.DEFAULT_ACCENT, masks: dict[str, str] | None = None,
           encoders: tuple[str, ...] = ("h264_nvenc", "libx264"), progress: Callable[[float], None] | None = None,
           timeout: float | None = None, width: int = C.WIDTH) -> ExportResult:
    """`timeout` is each encoder's own budget (default 30x the reel, at least 120 s).
    `width` below 1080 renders a smaller copy (draft renders); it must be even and at least 180."""
    if isinstance(width, bool) or not isinstance(width, int) or width % 2 or not 180 <= width <= C.WIDTH:
        raise ExportError(f"Export width must be an even number from 180 to {C.WIDTH}, got {width!r}")
    _check(project, accent)
```

In the encoder loop, after `assets.encoder = encoder` add `assets.width = width`, and change `_verify(part, total)` to `_verify(part, total, width)`. Replace `_verify` with:

```python
def _verify(output: str, total: float, width: int = C.WIDTH) -> None:
    height = round(width * C.HEIGHT / C.WIDTH / 2) * 2
    try:
        info = probe(output)
    except MediaError as e:
        raise ExportError(f"Export produced no readable file: {e}") from None
    if (info.width, info.height) != (width, height) or not info.has_audio:
        raise ExportError(f"Export produced a {info.width}x{info.height} file (audio: {info.has_audio}).")
    if abs(info.duration - total) > 0.15:
        raise ExportError(f"Export produced {info.duration:.2f} s, expected {total:.2f} s.")
```

- [ ] **Step 5: Run the fast tests, then the new slow one**

Run: `uv run pytest tests/test_render_graph.py tests/test_export.py -m "not slow" -q`
Expected: all PASS.
Run: `uv run pytest tests/test_export.py::test_draft_width_export tests/test_export.py::test_full_export -q`
Expected: PASS.

- [ ] **Step 6: Commit**

```bash
git add reelcut/core/render/graph.py reelcut/export.py tests/test_export.py tests/test_render_graph.py
git commit -m "Export: optional smaller output width for fast draft renders (default stays 1080)" -m "Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```

---

### Task 5: Render a reel, and the studio commands (new, lint, render, frame)

**Files:**
- Create: `reelcut/studio/render.py`, `reelcut/studio/commands.py`
- Modify: `reelcut/cli.py`
- Test: `tests/test_studio_render.py`

**Interfaces:**
- Consumes: Tasks 1–4 (`load_spec`, `caption_text`, `new_reel`, `lint`, `has_errors`, `to_project`, `export(width=)`), `export.render_frame`, `ExportError`, `ExportResult`.
- Produces:
  - `render.DRAFT_WIDTH = 540`, `render.RenderResult(ok, errors, warnings, output)` with `as_dict()`, `render.output_path(folder, draft) -> Path`, `render.make_poster(video: Path, poster: Path) -> str | None`, `render.render_reel(root, slug, *, draft=False, progress=None, timeout=None, probe=None, export_fn=None) -> RenderResult`, `render.frame_reel(root, slug, seconds, width=540, *, probe=None) -> Path`.
  - Files: `reels/<slug>/out/reel.mp4` (or `draft.mp4`), `out/poster.jpg`, `out/caption.txt`, `out/frame-<t>.png`.
  - `commands.add_parsers(sub)`, `commands.COMMANDS: dict[str, Callable[[Namespace], int]]`, `commands.new_slug(args)`, `commands.frame_slug(args)`. Later tasks add entries to `add_parsers` and `COMMANDS`.
  - CLI: `reelcut new <slug> [--platform P] [--force]`, `reelcut lint <slug> [--json]`, `reelcut render <slug> [--draft] [--json]`, `reelcut frame <slug> <seconds> [--width N]`.

- [ ] **Step 1: Write the failing tests**

Create `tests/test_studio_render.py`:

```python
import json
import shutil
from pathlib import Path

import pytest

from reelcut.cli import main
from reelcut.export import ExportError, ExportResult
from reelcut.media import probe
from reelcut.studio import render as studio_render
from reelcut.studio.spec import load_spec


def write_spec(studio, slug="demo", **extra):
    spec = {"title": "Demo", "platform": "instagram",
            "clips": [{"file": "landscape.mp4", "end": 2.0}, {"file": "portrait.mp4", "end": 2.0}],
            "texts": [{"text": "Hook", "at": 0.0, "duration": 1.5, "size": 80}],
            "post": {"caption": "Hello", "hashtags": ["#demo"]}, **extra}
    folder = studio / "reels" / slug
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "spec.json").write_text(json.dumps(spec))
    return folder


@pytest.fixture
def ws(studio, media):
    shutil.copy(media["landscape"], studio / "media/landscape.mp4")
    shutil.copy(media["portrait"], studio / "media/portrait.mp4")
    shutil.copy(media["song"], studio / "media/song.m4a")
    return studio


def fake_export(calls):
    def export(project, output, *, width, progress, timeout):
        calls.append((width, Path(output).name, len(project.clips)))
        Path(output).parent.mkdir(parents=True, exist_ok=True)
        Path(output).write_bytes(b"mp4")
        progress(1.0)
        return ExportResult(str(output), "libx264", 4.0, ["a warning"])
    return export


def test_new_makes_a_skeleton(studio, capsys):
    assert main(["new", "demo", "--platform", "tiktok"]) == 0
    assert load_spec(studio / "reels/demo/spec.json").platform == "tiktok"
    assert main(["new", "demo"]) == 1
    assert "already exists" in capsys.readouterr().err


def test_new_refuses_a_bad_name(studio, capsys):
    assert main(["new", "Bad Name"]) == 1
    assert "bad reel name" in capsys.readouterr().err


def test_lint_command(studio, capsys):
    main(["new", "demo"])
    capsys.readouterr()
    assert main(["lint", "demo"]) == 1
    assert "error: clips: the reel has no clips" in capsys.readouterr().out
    assert main(["lint", "demo", "--json"]) == 1
    data = json.loads(capsys.readouterr().out)
    assert data["ok"] is False and data["issues"][0]["where"] == "clips"


def test_lint_missing_reel(studio, capsys):
    assert main(["lint", "ghost"]) == 1
    assert "reelcut:" in capsys.readouterr().err


def test_render_writes_video_caption_and_poster(ws, monkeypatch):
    write_spec(ws)
    calls = []
    monkeypatch.setattr(studio_render, "make_poster", lambda video, poster: poster.write_bytes(b"jpg") and None)
    result = studio_render.render_reel(ws, "demo", export_fn=fake_export(calls), progress=lambda p: None)
    assert result.ok and result.warnings == ["a warning"]
    assert calls == [(1080, "reel.mp4", 2)]
    out = ws / "reels/demo/out"
    assert (out / "caption.txt").read_text() == "Hello\n\n#demo\n"
    assert (out / "poster.jpg").exists()


def test_draft_render_is_540_wide_and_keeps_an_existing_poster(ws, monkeypatch):
    write_spec(ws)
    (ws / "reels/demo/out").mkdir(parents=True)
    (ws / "reels/demo/out/poster.jpg").write_bytes(b"old")
    calls = []
    monkeypatch.setattr(studio_render, "make_poster", lambda video, poster: pytest.fail("poster remade"))
    result = studio_render.render_reel(ws, "demo", draft=True, export_fn=fake_export(calls), progress=lambda p: None)
    assert result.ok and calls == [(540, "draft.mp4", 2)]


def test_lint_errors_block_the_render(ws):
    write_spec(ws, clips=[{"file": "missing.mp4", "end": 1.0}])
    result = studio_render.render_reel(ws, "demo", export_fn=lambda *a, **k: pytest.fail("rendered"))
    assert not result.ok and "clips[0].file" in result.errors[0]


def test_export_failure_is_reported(ws):
    write_spec(ws)

    def broken(*a, **k):
        raise ExportError("Export failed: boom")

    result = studio_render.render_reel(ws, "demo", export_fn=broken)
    assert result.as_dict() == {"ok": False, "errors": ["Export failed: boom"], "warnings": [], "output": None}


def test_render_command_json(ws, monkeypatch, capsys):
    write_spec(ws)
    monkeypatch.setattr(studio_render, "export", fake_export([]))
    monkeypatch.setattr(studio_render, "make_poster", lambda video, poster: None)
    assert main(["render", "demo", "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["ok"] is True


def test_old_new_and_frame_still_work(media, tmp_path, capsys):
    reel = tmp_path / "p.reel"
    assert main(["new", str(reel), media["landscape"]]) == 0
    assert main(["frame", str(reel), "0.5", str(tmp_path / "f.png")]) == 0
    assert (tmp_path / "f.png").read_bytes()[:4] == b"\x89PNG"


@pytest.mark.slow
def test_end_to_end_new_lint_render_frame(ws, capsys):
    assert main(["new", "demo"]) == 0
    write_spec(ws, music={"file": "song.m4a"})
    assert main(["lint", "demo"]) == 0
    assert main(["render", "demo"]) == 0
    out = ws / "reels/demo/out"
    info = probe(out / "reel.mp4")
    assert (info.width, info.height) == (1080, 1920)
    assert info.duration == pytest.approx(4.0, abs=0.15)
    assert (out / "poster.jpg").stat().st_size > 1000
    assert (out / "caption.txt").read_text().startswith("Hello")
    assert main(["render", "demo", "--draft"]) == 0
    draft = probe(out / "draft.mp4")
    assert (draft.width, draft.height) == (540, 960)
    capsys.readouterr()
    assert main(["frame", "demo", "0.5"]) == 0
    assert Path(capsys.readouterr().out.strip()) == out / "frame-0.50.png"
    assert (out / "frame-0.50.png").read_bytes()[:4] == b"\x89PNG"
```

- [ ] **Step 2: Run them to see them fail**

Run: `uv run pytest tests/test_studio_render.py -m "not slow" -q`
Expected: FAIL with `ImportError` (no `reelcut.studio.render`).

- [ ] **Step 3: Write the render module**

Create `reelcut/studio/render.py`:

```python
"""Renders a reel: lint, convert to the engine's Project, export, then poster and caption.txt."""

from __future__ import annotations

import subprocess
from collections.abc import Callable
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

from ..core import constants as C
from ..export import ExportError, export, render_frame
from .convert import Probe, to_project
from .lint import lint
from .spec import caption_text, load_spec
from .workspace import atomic_write, reel_dir

DRAFT_WIDTH = 540
POSTER_TIMEOUT_S = 60


@dataclass
class RenderResult:
    ok: bool
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    output: str | None = None

    def as_dict(self) -> dict[str, Any]:
        return asdict(self)


def output_path(folder: Path, draft: bool) -> Path:
    return folder / "out" / ("draft.mp4" if draft else "reel.mp4")


def make_poster(video: Path, poster: Path) -> str | None:
    """A 540-wide JPG from half a second in. Returns a warning, or None when it worked."""
    try:
        out = subprocess.run(
            ["ffmpeg", "-hide_banner", "-loglevel", "error", "-nostdin", "-y", "-ss", "0.5", "-i", str(video),
             "-frames:v", "1", "-vf", "scale=540:-2", "-q:v", "3", str(poster)],
            capture_output=True, text=True, timeout=POSTER_TIMEOUT_S)
    except (OSError, subprocess.TimeoutExpired) as e:
        return f"poster: {e}"
    return None if out.returncode == 0 and poster.exists() else f"poster: {out.stderr.strip()[-300:]}"


def render_reel(root: Path, slug: str, *, draft: bool = False, progress: Callable[[float], None] | None = None,
                timeout: float | None = None, probe: Probe | None = None,
                export_fn: Callable[..., Any] | None = None) -> RenderResult:
    export_fn = export_fn or export
    folder = reel_dir(root, slug)
    spec = load_spec(folder / "spec.json")
    issues = lint(spec, root, slug, probe=probe)
    errors = [str(i) for i in issues if i.level == "error"]
    warnings = [str(i) for i in issues if i.level == "warning"]
    if errors:
        return RenderResult(False, errors, warnings)
    project = to_project(spec, root, slug, probe=probe)
    output = output_path(folder, draft)
    try:
        result = export_fn(project, output, width=DRAFT_WIDTH if draft else C.WIDTH, progress=progress,
                           timeout=timeout)
    except ExportError as e:
        return RenderResult(False, [str(e)], warnings)
    warnings += result.warnings
    poster = folder / "out/poster.jpg"
    if not draft or not poster.exists():
        problem = make_poster(output, poster)
        if problem:
            warnings.append(problem)
    atomic_write(folder / "out/caption.txt", caption_text(spec) + "\n")
    return RenderResult(True, [], warnings, str(output))


def frame_reel(root: Path, slug: str, seconds: float, width: int = 540, *, probe: Probe | None = None) -> Path:
    folder = reel_dir(root, slug)
    project = to_project(load_spec(folder / "spec.json"), root, slug, probe=probe)
    png = render_frame(project, seconds, width)
    path = folder / "out" / f"frame-{seconds:.2f}.png"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(png)
    return path
```

- [ ] **Step 4: Write the studio commands**

Create `reelcut/studio/commands.py`:

```python
"""The Reel Studio commands of `reelcut`. cli.py adds these parsers and dispatches through COMMANDS."""

from __future__ import annotations

import argparse
import json
import sys
from collections.abc import Callable

from . import workspace
from .lint import has_errors, lint
from .render import frame_reel, render_reel
from .spec import load_spec, new_reel


def add_parsers(sub) -> None:
    p = sub.add_parser("lint", help="check a Reel Studio reel (errors block rendering)")
    p.add_argument("slug")
    p.add_argument("--json", action="store_true", help="print one JSON line")

    p = sub.add_parser("render", help="render a Reel Studio reel to reels/<slug>/out/reel.mp4")
    p.add_argument("slug")
    p.add_argument("--draft", action="store_true", help="540x960, faster, to out/draft.mp4")
    p.add_argument("--json", action="store_true", help="print one JSON line")


def new_slug(args: argparse.Namespace) -> int:
    path = new_reel(workspace.ensure(), args.project, args.platform, args.force)
    print(f"Made {path}")
    return 0


def frame_slug(args: argparse.Namespace) -> int:
    print(frame_reel(workspace.ensure(), args.project, args.seconds, args.width))
    return 0


def cmd_lint(args: argparse.Namespace) -> int:
    root = workspace.ensure()
    spec = load_spec(workspace.reel_dir(root, args.slug) / "spec.json")
    issues = lint(spec, root, args.slug)
    if args.json:
        print(json.dumps({"ok": not has_errors(issues), "issues": [i.as_dict() for i in issues]}))
    else:
        for i in issues:
            print(f"{i.level}: {i}")
        if not issues:
            print("No problems.")
    return 1 if has_errors(issues) else 0


def cmd_render(args: argparse.Namespace) -> int:
    root = workspace.ensure()

    def show(p: float) -> None:
        if not args.json:
            print(f"\r{p * 100:5.1f}%", end="", file=sys.stderr, flush=True)

    result = render_reel(root, args.slug, draft=args.draft, progress=show)
    if not args.json:
        print(file=sys.stderr)
    for w in result.warnings:
        print(f"reelcut: warning: {w}", file=sys.stderr)
    if args.json:
        print(json.dumps(result.as_dict()))
    elif result.ok:
        print(f"Rendered {result.output}")
    else:
        for e in result.errors:
            print(f"reelcut: {e}", file=sys.stderr)
    return 0 if result.ok else 1


COMMANDS: dict[str, Callable[[argparse.Namespace], int]] = {"lint": cmd_lint, "render": cmd_render}
```

- [ ] **Step 5: Wire them into the CLI**

In `reelcut/cli.py`:

Add the import after `from .media import MediaError, clip_from_file, probe`:

```python
from .studio import commands as studio
```

Replace the `new` parser block with:

```python
    p = sub.add_parser("new", help="make a project from media files, or a Reel Studio reel when only a name is given")
    p.add_argument("project", help="a .reel path, or a reel name (slug) when no media files follow")
    p.add_argument("clips", nargs="*")
    p.add_argument("--force", action="store_true", help="replace an existing project or reel")
    p.add_argument("--platform", choices=C.PLATFORMS, default="instagram", help="for a new Reel Studio reel")
```

Replace the `frame` parser block with:

```python
    p = sub.add_parser("frame", help="render one frame to a PNG (a reel name and no output: reels/<slug>/out/)")
    p.add_argument("project")
    p.add_argument("seconds", type=_seconds)
    p.add_argument("output", nargs="?")
    p.add_argument("--width", type=_width, default=540)
```

Just before `return parser` in `build_parser`, add `    studio.add_parsers(sub)`.

At the top of `_new` add:

```python
    if not args.clips:
        return studio.new_slug(args)
```

At the top of `_frame` add:

```python
    if args.output is None:
        return studio.frame_slug(args)
```

Replace the `COMMANDS = {...}` line with:

```python
COMMANDS = {"new": _new, "export": _export, "frame": _frame, "photos": _photos, "import": _import, "probe": _probe,
            **studio.COMMANDS}
```

- [ ] **Step 6: Run the tests**

Run: `uv run pytest tests/test_studio_render.py tests/test_cli.py -m "not slow" -q`
Expected: all PASS.
Run: `uv run pytest tests/test_studio_render.py -m slow -q`
Expected: PASS (`test_end_to_end_new_lint_render_frame`).

- [ ] **Step 7: Commit**

```bash
git add reelcut/studio/render.py reelcut/studio/commands.py reelcut/cli.py tests/test_studio_render.py
git commit -m "Reel Studio: reelcut new/lint/render/frame for reels, with poster and caption.txt next to the render" -m "Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```

---

### Task 6: Background jobs, the window server and the UI shell

**Files:**
- Create: `reelcut/studio/jobs.py`, `reelcut/studio/routes.py`, `reelcut/studio/app.py`
- Create: `reelcut/studio/ui/index.html`, `reelcut/studio/ui/style.css`, `reelcut/studio/ui/app.js`
- Modify: `reelcut/studio/commands.py` (`reelcut app`)
- Test: `tests/test_studio_jobs.py`, `tests/test_studio_app.py`, `tests/test_studio_ui.py`

**Interfaces:**
- Consumes: `workspace.ensure`, `reelcut.media.MediaError`, `reelcut.export.ExportError`.
- Produces:
  - `jobs.Job` (`id, kind, key, timeout, log_path, status ("running"|"done"|"failed"|"timed out"), progress, message, result, started, finished`; methods `set_progress(float)`, `write(line)`, `view() -> dict`), `jobs.Jobs(log_dir)` with `start(kind, key, work: Callable[[Job], dict | None], timeout: float) -> Job` (raises `ValueError` if the same kind+key is running), `get(id) -> Job | None`, `list() -> list[dict]`. A work function returns `{"ok": bool, "errors": [...], ...}`; `ok` false → status `failed`, `message` = errors joined.
  - `routes.App(root, port, jobs, lock, last_seen)`, `routes.FileReply(path, ctype)`, `routes.GET`, `routes.POST`, decorators `routes.get(path)` / `routes.post(path)`. GET handlers: `(app, query: dict[str, str]) -> dict | FileReply`. POST handlers: `(app, body: dict) -> dict`.
  - `app.PAGE_MODULES: tuple[str, ...]` (page API modules imported for their routes; each later page task appends its module name), `app.ERRORS` (exception types answered with 400), `app.THEME_FILE`, `app.theme()`, `app.make_server(root, port) -> (ThreadingHTTPServer, App)`, `app.serve(root, port)`.
  - Built-in routes: `GET /` , `GET /ui/<name>.js|css`, `GET /favicon.png`, `GET /files/<rel>` (whitelist below, HTTP Range), `GET /api/ping`, `GET /api/theme`, `GET /api/jobs`, `GET /api/job?id=`.
  - `/files/` whitelist: `reels/<slug>/out/{reel.mp4, draft.mp4, poster.jpg, frame-<n>.<nn>.png}` and `.cache/thumbs/<40 hex>.jpg`.
  - UI contract (`ui/app.js`, global functions for page scripts): `$`, `$$`, `esc(s)`, `toast(msg, err=false)`, `api(path) -> json`, `post(path, body) -> json` (sends `X-RS: 1`, throws on `ok: false`), `busy(btn, fn)`, `watchJob(id, onTick) -> job`, `copyText(text)`, `fmtSeconds(s)`, `Pages` registry (`Pages.<view> = {show(), tick()}`), `showView(name)`. Each page renders into `<section class="view" id="view-<name>">`. Page scripts are added after the `<!-- page scripts -->` marker in `index.html`.
  - CLI: `reelcut app [--port 8766]`.

- [ ] **Step 1: Write the failing job tests**

Create `tests/test_studio_jobs.py`:

```python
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
```

- [ ] **Step 2: Write the failing server tests**

Create `tests/test_studio_app.py`:

```python
import http.client
import json
import threading
import time

import pytest

from reelcut.cli import build_parser
from reelcut.studio import app as app_mod
from reelcut.studio import routes
from reelcut.studio.app import make_server


@pytest.fixture
def server(studio):
    httpd, app = make_server(studio, 0)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    yield app
    httpd.shutdown()
    httpd.server_close()


def request(app, method, path, body=None, headers=None, host=None):
    conn = http.client.HTTPConnection("127.0.0.1", app.port, timeout=10)
    h = {"Host": host or f"127.0.0.1:{app.port}"}
    data = None
    if body is not None:
        data = body if isinstance(body, (bytes, str)) else json.dumps(body)
        h["Content-Type"] = "application/json"
    h.update(headers or {})
    conn.request(method, path, body=data, headers=h)
    r = conn.getresponse()
    out = r.status, {k.lower(): v for k, v in r.getheaders()}, r.read()
    conn.close()
    return out


def post(app, path, body=None, **kw):
    return request(app, "POST", path, body if body is not None else {}, headers={"X-RS": "1"}, **kw)


def test_index_and_ui_files(server):
    status, headers, body = request(server, "GET", "/")
    assert status == 200 and b"Reel Studio" in body and b"/ui/app.js" in body
    status, headers, _ = request(server, "GET", "/ui/app.js")
    assert status == 200 and headers["content-type"].startswith("text/javascript")
    assert request(server, "GET", "/ui/style.css")[0] == 200
    assert request(server, "GET", "/ui/missing.js")[0] == 404
    assert request(server, "GET", "/ui/../app.py")[0] == 404


@pytest.mark.parametrize("host", ["evil.com", "evil.com:8766", "127.0.0.1:1", "localhost"])
def test_foreign_host_is_refused(server, host):
    assert request(server, "GET", "/api/ping", host=host)[0] == 403
    assert post(server, "/api/ping", host=host)[0] == 403


def test_localhost_host_is_fine(server):
    assert request(server, "GET", "/api/ping", host=f"localhost:{server.port}")[0] == 200


def test_post_needs_the_x_rs_header(server, monkeypatch):
    monkeypatch.setitem(routes.POST, "/api/test-echo", lambda app, body: {"ok": True, "got": body})
    assert request(server, "POST", "/api/test-echo", {"a": 1})[0] == 403
    status, _, body = post(server, "/api/test-echo", {"a": 1})
    assert status == 200 and json.loads(body) == {"ok": True, "got": {"a": 1}}


def test_unknown_endpoint_and_bad_bodies(server, monkeypatch):
    monkeypatch.setitem(routes.POST, "/api/test-echo", lambda app, body: {"ok": True})
    assert post(server, "/api/nope")[0] == 404
    assert request(server, "GET", "/api/nope")[0] == 404
    assert post(server, "/api/test-echo", "not json")[0] == 400
    assert post(server, "/api/test-echo", "[1, 2]")[0] == 400


def test_handler_errors(server, monkeypatch):
    def bad(app, body):
        raise ValueError("that reel doesn't exist")

    def crash(app, body):
        raise KeyError("x")

    monkeypatch.setitem(routes.POST, "/api/test-bad", bad)
    monkeypatch.setitem(routes.POST, "/api/test-crash", crash)
    status, _, body = post(server, "/api/test-bad")
    assert status == 400 and json.loads(body) == {"ok": False, "errors": ["that reel doesn't exist"]}
    status, _, body = post(server, "/api/test-crash")
    assert status == 500 and json.loads(body)["ok"] is False


def test_theme_fallback_and_file(server, monkeypatch, tmp_path):
    monkeypatch.setattr(app_mod, "THEME_FILE", tmp_path / "missing.toml")
    data = json.loads(request(server, "GET", "/api/theme")[2])
    assert data["background"] == "#16161A"
    theme = tmp_path / "colors.toml"
    theme.write_text('background = "#000000"\naccent = "#123456"\n')
    monkeypatch.setattr(app_mod, "THEME_FILE", theme)
    data = json.loads(request(server, "GET", "/api/theme")[2])
    assert (data["background"], data["accent"], data["foreground"]) == ("#000000", "#123456", "#E8E6E3")


@pytest.fixture
def video(studio):
    out = studio / "reels/demo/out"
    out.mkdir(parents=True)
    (out / "reel.mp4").write_bytes(bytes(range(256)) * 4)
    return out / "reel.mp4"


def test_files_full_and_ranges(server, video):
    status, headers, body = request(server, "GET", "/files/reels/demo/out/reel.mp4")
    assert status == 200 and len(body) == 1024 and headers["accept-ranges"] == "bytes"
    assert headers["content-type"] == "video/mp4"
    status, headers, body = request(server, "GET", "/files/reels/demo/out/reel.mp4", headers={"Range": "bytes=10-19"})
    assert status == 206 and headers["content-range"] == "bytes 10-19/1024" and body == bytes(range(10, 20))
    status, _, body = request(server, "GET", "/files/reels/demo/out/reel.mp4", headers={"Range": "bytes=-5"})
    assert status == 206 and body == bytes(range(251, 256))
    status, _, body = request(server, "GET", "/files/reels/demo/out/reel.mp4", headers={"Range": "bytes=1000-"})
    assert status == 206 and len(body) == 24
    assert request(server, "GET", "/files/reels/demo/out/reel.mp4", headers={"Range": "bytes=2000-"})[0] == 416
    assert request(server, "GET", "/files/reels/demo/out/reel.mp4?v=123")[0] == 200


def test_files_outside_the_whitelist(server, video, studio, tmp_path):
    (studio / "reels/demo/spec.json").write_text("{}")
    (studio / "settings.json").write_text("{}")
    for path in ["/files/reels/demo/spec.json", "/files/settings.json", "/files/../settings.json",
                 "/files/reels/demo/out/../spec.json", "/files/reels/demo/out/other.mp4"]:
        assert request(server, "GET", path)[0] == 404, path
    secret = tmp_path / "secret.jpg"
    secret.write_bytes(b"secret")
    (studio / "reels/demo/out/poster.jpg").symlink_to(secret)
    assert request(server, "GET", "/files/reels/demo/out/poster.jpg")[0] == 404


def test_jobs_routes(server):
    job = server.jobs.start("test", "k", lambda job: {"ok": True, "n": 1}, 10)
    for _ in range(100):
        data = json.loads(request(server, "GET", f"/api/job?id={job.id}")[2])
        if data["job"]["status"] != "running":
            break
        time.sleep(0.02)
    assert data["job"]["status"] == "done" and data["job"]["result"]["n"] == 1
    assert json.loads(request(server, "GET", "/api/jobs")[2])["jobs"][0]["id"] == job.id
    assert request(server, "GET", "/api/job?id=nope")[0] == 400


def test_requests_count_as_activity(server):
    server.last_seen = 0
    request(server, "GET", "/api/ping")
    assert server.last_seen > 0


def test_app_command_defaults_to_port_8766():
    assert build_parser().parse_args(["app"]).port == 8766
```

Create `tests/test_studio_ui.py`:

```python
import shutil
import subprocess
from pathlib import Path

import pytest

UI = Path(__file__).resolve().parent.parent / "reelcut/studio/ui"


@pytest.mark.parametrize("script", sorted(p.name for p in UI.glob("*.js")))
def test_ui_script_parses(script):
    node = shutil.which("node")
    if not node:
        pytest.skip("node is not installed")
    out = subprocess.run([node, "--check", str(UI / script)], capture_output=True, text=True, timeout=30)
    assert out.returncode == 0, out.stderr


def test_every_page_script_is_loaded():
    html = (UI / "index.html").read_text()
    for script in UI.glob("*.js"):
        assert f'src="/ui/{script.name}"' in html, script.name
```

- [ ] **Step 3: Run them to see them fail**

Run: `uv run pytest tests/test_studio_jobs.py tests/test_studio_app.py tests/test_studio_ui.py -q`
Expected: FAIL with `ModuleNotFoundError: No module named 'reelcut.studio.jobs'`.

- [ ] **Step 4: Write the jobs module**

Create `reelcut/studio/jobs.py`:

```python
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
```

- [ ] **Step 5: Write the route registry**

Create `reelcut/studio/routes.py`:

```python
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
```

- [ ] **Step 6: Write the server**

Create `reelcut/studio/app.py`:

```python
"""The Reel Studio window: a stdlib HTTP server on 127.0.0.1 plus a single-page UI (ui/).

Security model, as in CarouselStudio: binds 127.0.0.1 only, rejects foreign Host headers (DNS
rebinding), and every state-changing request must carry the `X-RS` header, which a cross-origin
page cannot send without a CORS preflight this server never approves.
"""

from __future__ import annotations

import importlib
import json
import re
import subprocess
import threading
import time
import tomllib
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from importlib import resources
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, unquote, urlparse

from pydantic import ValidationError

from ..export import ExportError
from ..media import MediaError
from . import routes, workspace
from .jobs import Jobs
from .routes import App, FileReply

PAGE_MODULES: tuple[str, ...] = ()  # page API modules, imported for their route registrations
IDLE_SHUTDOWN_S = 30 * 60  # the UI pings every 30 s; with no window open the server exits
THEME_FILE = Path.home() / ".local/state/omarchy/current/theme/colors.toml"
ICON = Path(__file__).resolve().parents[2] / "assets/icon.png"
MAX_BODY = 1 << 20  # JSON only; nothing is uploaded through the window
FILES = re.compile(r"^(reels/[a-z0-9][a-z0-9-]{0,63}/out/(reel\.mp4|draft\.mp4|poster\.jpg|frame-[0-9]+\.[0-9]{2}\.png)"
                   r"|\.cache/thumbs/[0-9a-f]{40}\.jpg)$")
UI_NAME = re.compile(r"^[a-z]+\.(js|css)$")
CTYPES = {".mp4": "video/mp4", ".jpg": "image/jpeg", ".png": "image/png", ".js": "text/javascript; charset=utf-8",
          ".css": "text/css; charset=utf-8", ".html": "text/html; charset=utf-8"}
ERRORS: tuple[type[BaseException], ...] = (ValueError, ValidationError, OSError, subprocess.SubprocessError,
                                           MediaError, ExportError)


def theme() -> dict[str, str]:
    fallback = {
        "background": "#16161A", "foreground": "#E8E6E3", "accent": "#FF5A36", "muted": "#7A7873",
        "dark_foreground": "#9A978F", "dark_background": "#111114", "lighter_background": "#1F1F24",
        "selection": "#2A2A31", "red": "#E5534B", "yellow": "#D9A21B", "green": "#57AB5A", "mode": "dark",
    }
    try:
        data = tomllib.loads(THEME_FILE.read_text())
    except (OSError, tomllib.TOMLDecodeError):
        return fallback
    return {k: str(data.get(k, v)) for k, v in fallback.items()}


@routes.get("/api/ping")
def _ping(app: App, query: dict[str, str]) -> dict[str, Any]:
    return {"ok": True}


@routes.get("/api/theme")
def _theme(app: App, query: dict[str, str]) -> dict[str, Any]:
    return {"ok": True, **theme()}


@routes.get("/api/jobs")
def _jobs(app: App, query: dict[str, str]) -> dict[str, Any]:
    return {"ok": True, "jobs": app.jobs.list()}


@routes.get("/api/job")
def _job(app: App, query: dict[str, str]) -> dict[str, Any]:
    job = app.jobs.get(query.get("id", ""))
    if job is None:
        raise ValueError("no such job")
    return {"ok": True, "job": job.view()}


def make_handler(app: App) -> type[BaseHTTPRequestHandler]:
    class Handler(BaseHTTPRequestHandler):
        server_version = "ReelStudio"

        def log_message(self, format: str, *args: Any) -> None:  # quiet
            return

        def _send(self, status: int, body: bytes, ctype: str) -> None:
            self.send_response(status)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.end_headers()
            self.wfile.write(body)

        def _json(self, data: Any, status: int = 200) -> None:
            self._send(status, json.dumps(data).encode(), "application/json")

        def _not_found(self) -> None:
            self._send(HTTPStatus.NOT_FOUND, b"not found", "text/plain")

        def _guard(self) -> bool:
            app.last_seen = time.monotonic()
            if self.headers.get("Host") not in {f"127.0.0.1:{app.port}", f"localhost:{app.port}"}:
                self._send(HTTPStatus.FORBIDDEN, b"forbidden host", "text/plain")
                return False
            return True

        def do_GET(self) -> None:
            if not self._guard():
                return
            url = urlparse(self.path)
            path = url.path
            query = {k: v[-1] for k, v in parse_qs(url.query).items()}
            try:
                if path in ("/", "/index.html"):
                    self._ui("index.html")
                elif path.startswith("/ui/"):
                    name = path.removeprefix("/ui/")
                    self._ui(name) if UI_NAME.match(name) else self._not_found()
                elif path == "/favicon.png":
                    self._send_file(ICON, "image/png") if ICON.is_file() else self._not_found()
                elif path.startswith("/files/"):
                    self._workspace_file(unquote(path.removeprefix("/files/")))
                elif path in routes.GET:
                    reply = routes.GET[path](app, query)
                    if isinstance(reply, FileReply):
                        self._send_file(reply.path, reply.ctype)
                    else:
                        self._json(reply)
                else:
                    self._not_found()
            except ERRORS as e:
                self._json({"ok": False, "errors": [str(e)]}, 400)
            except Exception as e:  # never leave the page hanging on a crashed handler
                self._json({"ok": False, "errors": [f"unexpected error: {e}"]}, 500)

        def _ui(self, name: str) -> None:
            try:
                data = resources.files("reelcut.studio").joinpath("ui", name).read_bytes()
            except OSError:
                self._not_found()
                return
            self._send(200, data, CTYPES[Path(name).suffix])

        def _workspace_file(self, rel: str) -> None:
            if not FILES.match(rel):
                self._not_found()
                return
            root = app.root.resolve()
            target = (root / rel).resolve()
            if root not in target.parents or not target.is_file():
                self._not_found()
                return
            self._send_file(target, CTYPES[target.suffix])

        def _send_file(self, path: Path, ctype: str) -> None:
            size = path.stat().st_size
            start, end, status = 0, size - 1, 200
            rng = self.headers.get("Range")
            if rng:
                m = re.fullmatch(r"bytes=(\d*)-(\d*)", rng.strip())
                if m and m.group(1):
                    start = int(m.group(1))
                    end = min(int(m.group(2)), size - 1) if m.group(2) else size - 1
                elif m and m.group(2):
                    start = max(0, size - int(m.group(2)))
                if not m or not (m.group(1) or m.group(2)) or start > end or start >= size:
                    self.send_response(HTTPStatus.REQUESTED_RANGE_NOT_SATISFIABLE)
                    self.send_header("Content-Range", f"bytes */{size}")
                    self.send_header("Content-Length", "0")
                    self.end_headers()
                    return
                status = 206
            self.send_response(status)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(end - start + 1))
            self.send_header("Accept-Ranges", "bytes")
            self.send_header("Cache-Control", "no-cache")
            self.send_header("X-Content-Type-Options", "nosniff")
            if status == 206:
                self.send_header("Content-Range", f"bytes {start}-{end}/{size}")
            self.end_headers()
            try:
                with path.open("rb") as f:
                    f.seek(start)
                    remaining = end - start + 1
                    while remaining > 0:
                        chunk = f.read(min(1 << 16, remaining))
                        if not chunk:
                            break
                        self.wfile.write(chunk)
                        remaining -= len(chunk)
            except (BrokenPipeError, ConnectionResetError):
                pass  # the video element cancels requests whenever it seeks

        def do_POST(self) -> None:
            if not self._guard():
                return
            if self.headers.get("X-RS") != "1":
                self._send(HTTPStatus.FORBIDDEN, b"missing X-RS header", "text/plain")
                return
            path = urlparse(self.path).path
            handler = routes.POST.get(path)
            if handler is None:
                self._json({"ok": False, "errors": [f"unknown endpoint {path}"]}, 404)
                return
            try:
                length = int(self.headers.get("Content-Length") or 0)
                if length > MAX_BODY:
                    raise ValueError("request too large")
                body = json.loads(self.rfile.read(length) or b"{}")
                if not isinstance(body, dict):
                    raise ValueError("the request body must be a JSON object")
                self._json(handler(app, body))
            except ERRORS as e:
                self._json({"ok": False, "errors": [str(e)]}, 400)
            except Exception as e:
                self._json({"ok": False, "errors": [f"unexpected error: {e}"]}, 500)

    return Handler


def make_server(root: Path, port: int) -> tuple[ThreadingHTTPServer, App]:
    for name in PAGE_MODULES:
        importlib.import_module(f".{name}", __package__)
    app = App(root=root, port=port, jobs=Jobs(root / ".logs"))
    httpd = ThreadingHTTPServer(("127.0.0.1", port), make_handler(app))
    httpd.daemon_threads = True
    app.port = httpd.server_address[1]  # port 0 (tests) picks a free one
    return httpd, app


def serve(root: Path, port: int) -> None:
    workspace.ensure(root)
    httpd, app = make_server(root, port)

    def watchdog() -> None:
        while True:
            time.sleep(60)
            if time.monotonic() - app.last_seen > IDLE_SHUTDOWN_S:
                httpd.shutdown()
                return

    threading.Thread(target=watchdog, daemon=True).start()
    print(f"Reel Studio on http://127.0.0.1:{app.port}/ (workspace {root})", flush=True)
    try:
        httpd.serve_forever()
    finally:
        httpd.server_close()
```

- [ ] **Step 7: Write the UI shell**

Create `reelcut/studio/ui/index.html`:

```html
<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Reel Studio</title>
<link rel="icon" href="/favicon.png">
<link rel="stylesheet" href="/ui/style.css">
</head>
<body>
<header>
  <div class="brand">Reel Studio</div>
  <nav id="nav">
    <button data-view="reels">Reels</button>
    <button data-view="schedule">Schedule</button>
    <button data-view="results">Results</button>
    <button data-view="media">Media</button>
    <button data-view="workflows">Workflows</button>
  </nav>
  <div class="spacer"></div>
  <span id="jobs" class="muted small"></span>
</header>
<main>
  <section class="view" id="view-reels"><div class="empty-page">Reels arrive with the next update.</div></section>
  <section class="view" id="view-schedule"><div class="empty-page">The schedule arrives with a later update.</div></section>
  <section class="view" id="view-results"><div class="empty-page">Results arrive with a later update.</div></section>
  <section class="view" id="view-media"><div class="empty-page">Media arrives with a later update.</div></section>
  <section class="view" id="view-workflows"><div class="empty-page">Workflows arrive with a later update.</div></section>
</main>
<div id="toast"></div>
<script src="/ui/app.js"></script>
<!-- page scripts -->
</body>
</html>
```

Create `reelcut/studio/ui/style.css`:

```css
:root {
  --bg: #16161a; --bg-2: #111114; --bg-3: #1f1f24; --sel: #2a2a31;
  --fg: #e8e6e3; --muted: #9a978f; --accent: #ff5a36;
  --red: #e5534b; --yellow: #d9a21b; --green: #57ab5a;
  --line: color-mix(in srgb, var(--fg) 12%, transparent);
  --soft: color-mix(in srgb, var(--fg) 6%, transparent);
  --r: 10px;
}
* { box-sizing: border-box; }
html, body { height: 100%; margin: 0; }
body { background: var(--bg); color: var(--fg); font: 14px/1.45 system-ui, sans-serif; display: flex; flex-direction: column; overflow: hidden; }
button, input, select, textarea { font: inherit; color: inherit; }
button { cursor: pointer; border: 1px solid var(--line); background: var(--soft); border-radius: 8px; padding: 6px 11px; white-space: nowrap; }
button:hover { background: var(--sel); }
button:disabled { opacity: .5; cursor: default; }
button.primary { background: var(--accent); border-color: transparent; color: var(--bg); font-weight: 600; }
button.ghost { background: transparent; border-color: transparent; }
button.danger { color: var(--red); }
button.busy { opacity: .6; cursor: progress; }
input, select, textarea { background: var(--bg-2); border: 1px solid var(--line); border-radius: 8px; padding: 6px 9px; width: 100%; }
input[type=checkbox] { width: auto; accent-color: var(--accent); }
textarea { resize: vertical; min-height: 60px; }
input:focus, select:focus, textarea:focus, button:focus-visible { outline: 2px solid var(--accent); outline-offset: 1px; }
label { display: block; color: var(--muted); font-size: 12px; margin: 8px 0 3px; }
label.inline { display: inline-flex; gap: 5px; align-items: center; margin: 0 10px 0 0; color: var(--fg); font-size: 13px; }
h2 { font-size: 12px; text-transform: uppercase; letter-spacing: .08em; color: var(--muted); margin: 18px 0 8px; font-weight: 600; }
.muted { color: var(--muted); }
.small { font-size: 12px; }
.err { color: var(--red); }
.warn { color: var(--yellow); }
.ok { color: var(--green); }

header { display: flex; align-items: center; gap: 16px; padding: 8px 16px; border-bottom: 1px solid var(--line); flex: none; }
.brand { font-weight: 700; }
nav { display: flex; gap: 2px; }
nav button { background: transparent; border-color: transparent; color: var(--muted); }
nav button[aria-selected=true] { color: var(--fg); background: var(--soft); }
.spacer { flex: 1; }
main { flex: 1; min-height: 0; display: flex; }
.view { flex: 1; min-height: 0; display: none; }
.view.on { display: flex; }
.page { flex: 1; overflow-y: auto; padding: 16px 20px; }
.empty-page { margin: auto; color: var(--muted); }
.row { display: flex; gap: 8px; align-items: center; flex-wrap: wrap; }
.grid2 { display: grid; grid-template-columns: 1fr 1fr; gap: 0 10px; }
.grid3 { display: grid; grid-template-columns: repeat(3, 1fr); gap: 0 10px; }
.card { border: 1px solid var(--line); border-radius: var(--r); padding: 12px 14px; background: var(--bg-2); }
.badge { display: inline-block; font-size: 11px; padding: 1px 7px; border-radius: 99px; background: var(--soft); color: var(--muted); }
.badge.linted { color: var(--yellow); }
.badge.rendered { color: var(--green); }
.badge.scheduled { color: var(--accent); }
.badge.posted { background: var(--green); color: var(--bg); }
.badge.broken, .badge.failed { color: var(--red); }

/* reels */
.list { width: 280px; flex: none; border-right: 1px solid var(--line); overflow-y: auto; padding: 8px; }
.item { display: flex; gap: 10px; padding: 8px; border-radius: var(--r); cursor: pointer; align-items: center; border: 1px solid transparent; }
.item:hover { background: var(--soft); }
.item.on { background: var(--sel); border-color: var(--line); }
.thumb { width: 44px; aspect-ratio: 9/16; border-radius: 6px; background: var(--bg-3) center/cover; flex: none; }
.item .t { font-weight: 600; font-size: 13px; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.item .s { color: var(--muted); font-size: 12px; }
.stage { flex: 1; min-width: 0; display: flex; flex-direction: column; align-items: center; justify-content: center; gap: 10px; padding: 16px; background: var(--bg-2); }
.phone { position: relative; height: min(calc(100vh - 200px), 760px); aspect-ratio: 9/16; border-radius: 24px; overflow: hidden; background: #000; box-shadow: 0 0 0 1px var(--line), 0 20px 60px rgba(0,0,0,.35); }
.phone video { width: 100%; height: 100%; object-fit: contain; display: block; }
.phone .empty { position: absolute; inset: 0; display: grid; place-items: center; text-align: center; color: var(--muted); padding: 24px; }
.safe { position: absolute; border: 2px dashed rgba(255,214,10,.85); pointer-events: none; }
.pui { position: absolute; inset: 0; pointer-events: none; color: #fff; text-shadow: 0 1px 2px rgba(0,0,0,.6); font-size: 11px; }
.pui .side { position: absolute; right: 3%; bottom: 22%; display: flex; flex-direction: column; gap: 14px; align-items: center; }
.pui .side i { width: 26px; height: 26px; border-radius: 50%; background: rgba(255,255,255,.85); display: block; }
.pui .who { position: absolute; left: 4%; bottom: 9%; right: 22%; }
.pui .who b { display: block; font-size: 12px; }
.pui .tag { position: absolute; top: 3%; left: 0; right: 0; text-align: center; font-weight: 600; opacity: .85; }
.progress { width: min(420px, 90%); height: 6px; border-radius: 99px; background: var(--soft); overflow: hidden; }
.progress i { display: block; height: 100%; width: 0; background: var(--accent); transition: width .3s; }
.inspector { width: 380px; flex: none; border-left: 1px solid var(--line); overflow-y: auto; padding: 4px 16px 24px; }
.issue { font-size: 12px; padding: 5px 8px; border-radius: 6px; margin: 3px 0; background: var(--soft); }
.issue.error { border-left: 3px solid var(--red); }
.issue.warning { border-left: 3px solid var(--yellow); }
.edit { border-top: 1px solid var(--line); padding: 8px 0; }

/* tables */
table { border-collapse: collapse; width: 100%; }
th, td { text-align: left; padding: 6px 8px; border-bottom: 1px solid var(--line); vertical-align: middle; }
th { color: var(--muted); font-weight: 600; font-size: 12px; }
td.num, th.num { text-align: right; font-variant-numeric: tabular-nums; }
.mthumb { width: 64px; height: 64px; object-fit: cover; border-radius: 6px; background: var(--bg-3); display: block; }

/* schedule */
.week { display: grid; grid-template-columns: repeat(7, minmax(0, 1fr)); gap: 8px; }
.day { border: 1px solid var(--line); border-radius: var(--r); min-height: 180px; padding: 8px; background: var(--bg-2); }
.day h3 { margin: 0 0 6px; font-size: 12px; color: var(--muted); font-weight: 600; }
.day.today { border-color: var(--accent); }
.entry { padding: 6px 8px; border-radius: 8px; background: var(--soft); margin-bottom: 6px; cursor: pointer; font-size: 12px; }
.entry:hover { background: var(--sel); }
.chip { display: inline-block; padding: 2px 8px; border-radius: 99px; border: 1px solid var(--line); font-size: 12px; margin: 0 4px 4px 0; }
.events { font-size: 12px; max-height: 180px; overflow-y: auto; }

/* dialogs */
dialog { background: var(--bg); color: var(--fg); border: 1px solid var(--line); border-radius: 14px; padding: 18px; width: min(560px, 92vw); max-height: 88vh; overflow-y: auto; }
dialog::backdrop { background: rgba(0,0,0,.55); }

/* workflows */
.cards { display: grid; grid-template-columns: repeat(auto-fill, minmax(420px, 1fr)); gap: 14px; align-items: start; }
pre.prompt { white-space: pre-wrap; background: var(--bg-3); border-radius: 8px; padding: 10px; max-height: 320px; overflow-y: auto; font-size: 12px; }

#toast { position: fixed; bottom: 18px; left: 50%; transform: translateX(-50%); background: var(--bg-3); border: 1px solid var(--line); padding: 8px 14px; border-radius: 10px; opacity: 0; pointer-events: none; transition: opacity .2s; white-space: pre-wrap; max-width: 80vw; z-index: 10; }
#toast.on { opacity: 1; }
#toast.err { border-color: var(--red); }
```

Create `reelcut/studio/ui/app.js`:

```js
"use strict";
// Shared helpers for every page. Page scripts register Pages.<view> = { show(), tick() }.
const $ = (s, el = document) => el.querySelector(s);
const $$ = (s, el = document) => [...el.querySelectorAll(s)];
const Pages = {};
let currentView = localStorage.getItem("rs.view") || "reels";

const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));

function toast(msg, err = false) {
  const t = $("#toast");
  t.textContent = msg;
  t.className = err ? "on err" : "on";
  clearTimeout(toast.timer);
  toast.timer = setTimeout(() => (t.className = ""), err ? 7000 : 2500);
}

async function api(path) {
  const r = await fetch(path);
  let j;
  try { j = await r.json(); } catch { throw new Error(`HTTP ${r.status}`); }
  if (!r.ok || j.ok === false) throw new Error((j.errors || [`HTTP ${r.status}`]).join("\n"));
  return j;
}

async function post(path, body = {}) {
  const r = await fetch(path, { method: "POST", headers: { "Content-Type": "application/json", "X-RS": "1" }, body: JSON.stringify(body) });
  let j;
  try { j = await r.json(); } catch { throw new Error(`HTTP ${r.status}`); }
  if (!r.ok || j.ok === false) throw new Error((j.errors || [`HTTP ${r.status}`]).join("\n"));
  return j;
}

async function busy(btn, fn) {
  if (btn) { btn.disabled = true; btn.classList.add("busy"); }
  try { return await fn(); }
  catch (e) { toast(e.message, true); }
  finally { if (btn) { btn.disabled = false; btn.classList.remove("busy"); } }
}

async function watchJob(id, onTick) {
  for (;;) {
    const { job } = await api(`/api/job?id=${encodeURIComponent(id)}`);
    if (onTick) onTick(job);
    if (job.status !== "running") return job;
    await new Promise((r) => setTimeout(r, 700));
  }
}

async function copyText(text) {
  await navigator.clipboard.writeText(text);
  toast("Copied");
}

function fmtSeconds(s) {
  if (s === null || s === undefined) return "";
  const m = Math.floor(s / 60);
  return m ? `${m}:${String(Math.round(s % 60)).padStart(2, "0")}` : `${s.toFixed(1)} s`;
}

async function loadTheme() {
  try {
    const t = await api("/api/theme");
    const set = (k, v) => document.documentElement.style.setProperty(k, v);
    set("--bg", t.background); set("--bg-2", t.dark_background); set("--bg-3", t.lighter_background);
    set("--sel", t.selection); set("--fg", t.foreground); set("--muted", t.dark_foreground);
    set("--accent", t.accent); set("--red", t.red); set("--yellow", t.yellow); set("--green", t.green);
  } catch { /* keep the built-in colors */ }
}

function showView(name) {
  if (!document.getElementById("view-" + name)) name = "reels";
  currentView = name;
  localStorage.setItem("rs.view", name);
  $$("#nav button").forEach((b) => b.setAttribute("aria-selected", String(b.dataset.view === name)));
  $$(".view").forEach((v) => v.classList.toggle("on", v.id === "view-" + name));
  if (Pages[name] && Pages[name].show) Pages[name].show();
}

async function refreshJobs() {
  try {
    const { jobs } = await api("/api/jobs");
    const running = jobs.filter((j) => j.status === "running");
    $("#jobs").textContent = running.length ? `${running.length} job${running.length > 1 ? "s" : ""} running` : "";
  } catch { /* server gone; the next tick tries again */ }
}

$("#nav").addEventListener("click", (e) => {
  const b = e.target.closest("button[data-view]");
  if (b) showView(b.dataset.view);
});
// Page scripts load after this file and register before "load" fires.
window.addEventListener("load", () => { loadTheme(); showView(currentView); });
setInterval(() => { fetch("/api/ping").catch(() => {}); }, 30000);
setInterval(() => {
  refreshJobs();
  if (!document.hidden && Pages[currentView] && Pages[currentView].tick) Pages[currentView].tick();
}, 4000);
```

- [ ] **Step 8: Add `reelcut app`**

In `reelcut/studio/commands.py`, add to the end of `add_parsers`:

```python
    p = sub.add_parser("app", help="run the Reel Studio window server (127.0.0.1)")
    p.add_argument("--port", type=int, default=8766)
```

Add the handler above `COMMANDS`:

```python
def cmd_app(args: argparse.Namespace) -> int:
    from .app import serve

    serve(workspace.ensure(), args.port)
    return 0
```

and register it: `COMMANDS = {"lint": cmd_lint, "render": cmd_render, "app": cmd_app}`.

- [ ] **Step 9: Run the tests**

Run: `uv run pytest tests/test_studio_jobs.py tests/test_studio_app.py tests/test_studio_ui.py -q`
Expected: all PASS.

- [ ] **Step 10: Commit**

```bash
git add reelcut/studio/jobs.py reelcut/studio/routes.py reelcut/studio/app.py reelcut/studio/ui reelcut/studio/commands.py tests/test_studio_jobs.py tests/test_studio_app.py tests/test_studio_ui.py
git commit -m "Reel Studio: window server on 127.0.0.1 with host and X-RS guards, video ranges, background jobs and the page shell" -m "Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```

---

### Task 7: Reels page (list, player, lint, edits, render, agents)

After this task the window is usable: `uv run reelcut app` then open http://127.0.0.1:8766/.

**Files:**
- Create: `reelcut/studio/agents.py`, `reelcut/studio/api_reels.py`, `reelcut/studio/ui/reels.js`
- Modify: `reelcut/studio/app.py` (`PAGE_MODULES`), `reelcut/studio/ui/index.html` (script tag)
- Modify: `tests/conftest.py` (`client` fixture)
- Test: `tests/test_studio_reels.py`

**Interfaces:**
- Consumes: `routes`, `jobs`, `lint.lint/has_errors/safe_zone`, `render.render_reel`, `spec.*`, `workspace.*`.
- Produces:
  - `agents.AGENTS`, `agents.REELCUT` (`"uv run --project <repo> reelcut"`), `agents.available() -> list[str]`, `agents.prompt(task: "new"|"revise", *, slug="", note="", brief="") -> str`, `agents.launch(root, agent, text) -> None`, `agents.open_path(path) -> None`.
  - `api_reels.file_url(root, path) -> str | None`, `api_reels.reel_status(root, slug, issues, fresh) -> str` (Task 10 extends it), `api_reels.summary(root, slug) -> dict`, `api_reels.patch_spec(spec, path, value) -> ReelSpec`, `api_reels.EDITABLE`.
  - Routes: `GET /api/reels` → `{reels: [summary], agents}`; `GET /api/reel?slug=` → summary + `spec, issues, caption_text, safe{left,top,right,bottom as fractions}, revisions, has_words`; `POST /api/reel/patch {slug, path, value}` → `{issues}`; `POST /api/reel/render {slug, draft}` → `{job}`; `POST /api/reel/agent {slug, agent, note}`; `POST /api/agent {task: "new", agent, brief}`; `POST /api/reel/open {slug}`.
  - Summary fields: `slug, title, platform, status (draft|linted|rendered|broken; scheduled|posted from Task 10), stale, errors, warnings, poster, video, is_draft, updated, spec_error?`.
  - conftest `client` fixture: a running server on a free port; `client.get(path)` / `client.post(path, body)` → `(status, json_or_bytes)`, `client.wait_job(id) -> dict`, `client.app`.
  - The reels page calls `POST /api/reel/transcribe {slug, force}` (added in Task 8; until then the button shows the server's "unknown endpoint" message).

- [ ] **Step 1: Add the client fixture**

Append to `tests/conftest.py`:

```python
class StudioClient:
    """Talks to a running Reel Studio server like the page does (Host header, X-RS on POST)."""

    def __init__(self, app):
        self.app = app

    def _call(self, method, path, body=None):
        import http.client
        import json

        conn = http.client.HTTPConnection("127.0.0.1", self.app.port, timeout=30)
        headers = {"Host": f"127.0.0.1:{self.app.port}"}
        data = None
        if method == "POST":
            headers.update({"X-RS": "1", "Content-Type": "application/json"})
            data = json.dumps(body or {})
        conn.request(method, path, body=data, headers=headers)
        r = conn.getresponse()
        raw = r.read()
        conn.close()
        try:
            return r.status, json.loads(raw)
        except ValueError:
            return r.status, raw

    def get(self, path):
        return self._call("GET", path)

    def post(self, path, body=None):
        return self._call("POST", path, body)

    def wait_job(self, job_id, timeout=30.0):
        import time

        end = time.time() + timeout
        while time.time() < end:
            _, data = self.get(f"/api/job?id={job_id}")
            if data["job"]["status"] != "running":
                return data["job"]
            time.sleep(0.05)
        raise AssertionError("job never finished")


@pytest.fixture
def client(studio):
    import threading

    from reelcut.studio.app import make_server

    httpd, app = make_server(studio, 0)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    yield StudioClient(app)
    httpd.shutdown()
    httpd.server_close()
```

- [ ] **Step 2: Write the failing tests**

Create `tests/test_studio_reels.py`:

```python
import json
import os
import shutil
import time

import pytest

from reelcut.studio import agents, api_reels
from reelcut.studio.render import RenderResult
from reelcut.studio.spec import ReelSpec, load_spec, revisions

SPEC = {"title": "Demo", "platform": "instagram",
        "clips": [{"file": "landscape.mp4", "end": 2.0}, {"file": "portrait.mp4", "end": 2.0}],
        "texts": [{"text": "Hook", "at": 0.0, "duration": 1.5, "size": 80}],
        "post": {"caption": "Hello", "hashtags": ["#demo"]}}


@pytest.fixture
def ws(studio, media):
    shutil.copy(media["landscape"], studio / "media/landscape.mp4")
    shutil.copy(media["portrait"], studio / "media/portrait.mp4")
    folder = studio / "reels/demo"
    folder.mkdir(parents=True)
    (folder / "spec.json").write_text(json.dumps(SPEC))
    return studio


def test_empty_list(client):
    status, data = client.get("/api/reels")
    assert status == 200 and data["reels"] == [] and isinstance(data["agents"], list)


def test_list_and_detail(ws, client):
    _, data = client.get("/api/reels")
    (r,) = data["reels"]
    assert (r["slug"], r["title"], r["status"], r["errors"], r["poster"], r["video"]) == (
        "demo", "Demo", "linted", 0, None, None)
    status, d = client.get("/api/reel?slug=demo")
    assert status == 200
    assert d["spec"]["texts"][0]["text"] == "Hook"
    assert d["caption_text"] == "Hello\n\n#demo"
    assert d["safe"] == pytest.approx({"left": 40 / 1080, "top": 220 / 1920, "right": 950 / 1080, "bottom": 1500 / 1920})
    assert (d["revisions"], d["has_words"], d["issues"]) == (0, False, [])


def test_bad_slug_and_missing_reel(ws, client):
    assert client.get("/api/reel?slug=../x")[0] == 400
    assert client.get("/api/reel?slug=ghost")[0] == 400


def test_broken_spec_shows_as_broken(ws, client):
    (ws / "reels/demo/spec.json").write_text("{nope")
    _, data = client.get("/api/reels")
    assert data["reels"][0]["status"] == "broken" and data["reels"][0]["spec_error"]


def test_rendered_and_stale(ws, client):
    out = ws / "reels/demo/out"
    out.mkdir()
    (out / "reel.mp4").write_bytes(b"x")
    (out / "poster.jpg").write_bytes(b"x")
    r = client.get("/api/reels")[1]["reels"][0]
    assert r["status"] == "rendered" and r["video"].startswith("/files/reels/demo/out/reel.mp4?v=")
    assert r["poster"].startswith("/files/reels/demo/out/poster.jpg?v=")
    later = time.time() + 5
    os.utime(ws / "reels/demo/spec.json", (later, later))
    r = client.get("/api/reels")[1]["reels"][0]
    assert (r["status"], r["stale"]) == ("linted", True)


def test_draft_only_video(ws, client):
    out = ws / "reels/demo/out"
    out.mkdir()
    (out / "draft.mp4").write_bytes(b"x")
    r = client.get("/api/reels")[1]["reels"][0]
    assert r["video"].startswith("/files/reels/demo/out/draft.mp4") and r["is_draft"] is True


def test_patch_saves_with_a_revision(ws, client):
    status, data = client.post("/api/reel/patch", {"slug": "demo", "path": "texts.0.text", "value": "New hook"})
    assert status == 200 and data["issues"] == []
    assert load_spec(ws / "reels/demo/spec.json").texts[0].text == "New hook"
    assert len(revisions(ws / "reels/demo")) == 1


@pytest.mark.parametrize("path,value", [
    ("clips.0.file", "other.mp4"),       # not editable here
    ("texts.0.size", 999),               # out of range
    ("texts.5.text", "x"),               # no such text
    ("music.volume", 0.5),               # the reel has no music
    ("__class__", 1),
])
def test_bad_patches_change_nothing(ws, client, path, value):
    before = (ws / "reels/demo/spec.json").read_text()
    assert client.post("/api/reel/patch", {"slug": "demo", "path": path, "value": value})[0] == 400
    assert (ws / "reels/demo/spec.json").read_text() == before


def test_patch_spec_hashtags_and_numbers():
    spec = ReelSpec.model_validate(SPEC)
    assert api_reels.patch_spec(spec, "post.hashtags", "a, #b c").post.hashtags == ["#a", "#b", "#c"]
    assert api_reels.patch_spec(spec, "clips.1.end", 1.5).clips[1].end == 1.5
    assert api_reels.patch_spec(spec, "title", "New").title == "New"


def test_render_runs_as_a_job(ws, client, monkeypatch):
    seen = {}

    def fake(root, slug, *, draft, progress, timeout):
        seen.update(slug=slug, draft=draft)
        progress(0.5)
        return RenderResult(True, [], ["w"], str(root / "reels/demo/out/draft.mp4"))

    monkeypatch.setattr(api_reels, "render_reel", fake)
    status, data = client.post("/api/reel/render", {"slug": "demo", "draft": True})
    assert status == 200
    job = client.wait_job(data["job"]["id"])
    assert job["status"] == "done" and job["result"]["warnings"] == ["w"]
    assert seen == {"slug": "demo", "draft": True}


def test_failed_render_job(ws, client, monkeypatch):
    monkeypatch.setattr(api_reels, "render_reel",
                        lambda root, slug, **kw: RenderResult(False, ["clips[0].file: missing"], []))
    job = client.wait_job(client.post("/api/reel/render", {"slug": "demo"})[1]["job"]["id"])
    assert (job["status"], job["message"]) == ("failed", "clips[0].file: missing")


@pytest.fixture
def launched(monkeypatch):
    calls = []
    monkeypatch.setattr(agents.shutil, "which", lambda name: f"/usr/bin/{name}")
    monkeypatch.setattr(agents.subprocess, "Popen", lambda cmd, **kw: calls.append((cmd, kw)))
    return calls


def test_revise_with_an_agent(ws, client, launched):
    assert client.post("/api/reel/agent", {"slug": "demo", "agent": "codex", "note": "shorter hook"})[0] == 200
    (cmd, kw), = launched
    assert cmd[:4] == ["omarchy-agent", "--agent", "codex", "--prompt"]
    assert "reels/demo/spec.json: shorter hook" in cmd[4] and agents.REELCUT in cmd[4]
    assert kw["cwd"] == ws and kw["start_new_session"] is True


def test_new_reel_with_an_agent(ws, client, launched):
    assert client.post("/api/agent", {"task": "new", "agent": "claude", "brief": "coffee hacks"})[0] == 200
    assert "make a new reel: coffee hacks" in launched[0][0][4]


def test_unknown_agent_is_refused(ws, client, launched):
    assert client.post("/api/reel/agent", {"slug": "demo", "agent": "gpt"})[0] == 400
    assert client.post("/api/agent", {"task": "dance", "agent": "claude"})[0] == 400
    assert launched == []


def test_open_folder(ws, client, launched):
    assert client.post("/api/reel/open", {"slug": "demo"})[0] == 200
    assert launched[0][0] == ["xdg-open", str(ws / "reels/demo")]


def test_prompts_name_the_reelcut_command():
    assert agents.REELCUT.startswith("uv run --project ") and agents.REELCUT.endswith(" reelcut")
    assert "reelcut lint demo" in agents.prompt("revise", slug="demo").replace(agents.REELCUT, "reelcut")
    with pytest.raises(ValueError):
        agents.prompt("revise", slug="../x")
```

- [ ] **Step 3: Run them to see them fail**

Run: `uv run pytest tests/test_studio_reels.py -q`
Expected: FAIL with `ImportError: cannot import name 'agents'`.

- [ ] **Step 4: Write the agents module**

Create `reelcut/studio/agents.py`:

```python
"""Launching Claude Code or Codex in a terminal, in the workspace, with a ready prompt (like CarouselStudio)."""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

from .workspace import check_slug

AGENTS = ("claude", "codex")
REPO = Path(__file__).resolve().parents[2]
# Agents run in the workspace, where `reelcut` is usually not on PATH.
REELCUT = f"uv run --project {REPO} reelcut"


def available() -> list[str]:
    return [a for a in AGENTS if shutil.which(a)]


def prompt(task: str, *, slug: str = "", note: str = "", brief: str = "") -> str:
    if task == "new":
        about = f": {brief.strip()}" if brief.strip() else ""
        return (f"Read AGENTS.md, then make a new reel{about}. Start with `{REELCUT} context` and read "
                ".context/pack.md fully. Pick a short lowercase slug, write reels/<slug>/spec.json, then run "
                f"`{REELCUT} lint <slug>` until it reports no errors, `{REELCUT} render <slug> --draft`, and check "
                f"frames with `{REELCUT} frame <slug> <seconds>` before telling me it's ready.")
    if task == "revise":
        check_slug(slug)
        change = note.strip() or "make the hook stronger and fix any lint warnings"
        return (f"Read AGENTS.md. Revise reels/{slug}/spec.json: {change}. Run `{REELCUT} context` and read "
                f".context/pack.md first, then `{REELCUT} lint {slug}` until it is clean and "
                f"`{REELCUT} render {slug} --draft`; check frames with `{REELCUT} frame {slug} <seconds>`.")
    raise ValueError(f"unknown task {task!r}")


def launch(root: Path, agent: str, text: str) -> None:
    if agent not in AGENTS or not shutil.which(agent):
        raise ValueError(f"{agent!r} is not installed")
    if shutil.which("omarchy-agent"):
        cmd = ["omarchy-agent", "--agent", agent, "--prompt", text]
    else:
        cmd = ["xdg-terminal-exec", agent, text]
    # Detached on purpose: the terminal outlives the request, so no timeout applies.
    subprocess.Popen(cmd, cwd=root, start_new_session=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def open_path(path: Path) -> None:
    subprocess.Popen(["xdg-open", str(path)], start_new_session=True, stdout=subprocess.DEVNULL,
                     stderr=subprocess.DEVNULL)
```

- [ ] **Step 5: Write the Reels API**

Create `reelcut/studio/api_reels.py`:

```python
"""Reels page API: the list, one reel's detail, small edits, renders and the agent buttons."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

from ..core import constants as C
from . import agents, routes
from .lint import Issue, has_errors, lint, safe_zone
from .render import render_reel
from .routes import App
from .spec import ReelSpec, caption_text, load_spec, revisions, save_spec
from .workspace import check_slug, reel_dir, slugs

RENDER_TIMEOUT_S = 1800
EDITABLE = re.compile(
    r"title|post\.(caption|hashtags|first_comment)|captions\.(y|style|source)|look"
    r"|texts\.\d+\.(text|at|duration|x|y|size|color|entrance|style)"
    r"|clips\.\d+\.(start|end|speed|zoom|pan_x|pan_y|volume|transition|transition_seconds)"
    r"|overlays\.\d+\.(at|duration|start|x|y|scale)|music\.(volume|start|duck)")


def file_url(root: Path, path: Path) -> str | None:
    if not path.is_file():
        return None
    return f"/files/{path.relative_to(root).as_posix()}?v={path.stat().st_mtime_ns}"


def reel_status(root: Path, slug: str, issues: list[Issue], fresh: bool) -> str:
    if has_errors(issues):
        return "draft"
    return "rendered" if fresh else "linted"


def _load(root: Path, slug: object) -> tuple[Path, ReelSpec]:
    folder = reel_dir(root, check_slug(slug))
    if not (folder / "spec.json").is_file():
        raise ValueError(f"there is no reel named {slug}")
    return folder, load_spec(folder / "spec.json")


def _summary(root: Path, slug: str) -> tuple[dict[str, Any], ReelSpec | None, list[Issue]]:
    folder = reel_dir(root, slug)
    spec_path = folder / "spec.json"
    item: dict[str, Any] = {"slug": slug, "updated": spec_path.stat().st_mtime}
    try:
        spec = load_spec(spec_path)
    except (OSError, ValueError) as e:
        item.update(title=slug, platform="", status="broken", spec_error=str(e), errors=1, warnings=0,
                    poster=None, video=None, stale=False, is_draft=False)
        return item, None, []
    issues = lint(spec, root, slug)
    reel, draft = folder / "out/reel.mp4", folder / "out/draft.mp4"
    fresh = reel.is_file() and reel.stat().st_mtime >= spec_path.stat().st_mtime
    item.update(
        title=spec.title, platform=spec.platform, status=reel_status(root, slug, issues, fresh),
        stale=reel.is_file() and not fresh,
        errors=sum(i.level == "error" for i in issues), warnings=sum(i.level == "warning" for i in issues),
        poster=file_url(root, folder / "out/poster.jpg"),
        video=file_url(root, reel) or file_url(root, draft), is_draft=not reel.is_file() and draft.is_file(),
    )
    return item, spec, issues


def summary(root: Path, slug: str) -> dict[str, Any]:
    return _summary(root, slug)[0]


def patch_spec(spec: ReelSpec, path: object, value: Any) -> ReelSpec:
    if not isinstance(path, str) or not EDITABLE.fullmatch(path):
        raise ValueError(f"{path!r} can't be edited here")
    data = spec.model_dump(mode="json")
    keys = path.split(".")
    target: Any = data
    for key in keys[:-1]:
        if isinstance(target, list):
            index = int(key)
            if not 0 <= index < len(target):
                raise ValueError(f"{path}: there is no item {index + 1}")
            target = target[index]
        else:
            if target.get(key) is None:
                raise ValueError(f"{path}: the reel has no {key}")
            target = target[key]
    if keys[-1] == "hashtags" and isinstance(value, str):
        value = value.replace(",", " ").split()
    target[keys[-1]] = value
    return ReelSpec.model_validate(data)


@routes.get("/api/reels")
def list_reels(app: App, query: dict[str, str]) -> dict[str, Any]:
    items = [summary(app.root, s) for s in slugs(app.root)]
    return {"ok": True, "reels": sorted(items, key=lambda r: r["updated"], reverse=True), "agents": agents.available()}


@routes.get("/api/reel")
def reel_detail(app: App, query: dict[str, str]) -> dict[str, Any]:
    folder, _ = _load(app.root, query.get("slug"))
    item, spec, issues = _summary(app.root, folder.name)
    if spec is None:
        raise ValueError(item["spec_error"])
    left, top, right, bottom = safe_zone(spec.platform)
    return {"ok": True, **item, "spec": spec.model_dump(mode="json"), "issues": [i.as_dict() for i in issues],
            "caption_text": caption_text(spec), "revisions": len(revisions(folder)),
            "has_words": (folder / "words.json").is_file(),
            "safe": {"left": left / C.WIDTH, "top": top / C.HEIGHT, "right": right / C.WIDTH,
                     "bottom": bottom / C.HEIGHT}}


@routes.post("/api/reel/patch")
def reel_patch(app: App, body: dict[str, Any]) -> dict[str, Any]:
    with app.lock:
        folder, spec = _load(app.root, body.get("slug"))
        new = patch_spec(spec, body.get("path"), body.get("value"))
        save_spec(folder, new)
    return {"ok": True, "issues": [i.as_dict() for i in lint(new, app.root, folder.name)]}


@routes.post("/api/reel/render")
def reel_render(app: App, body: dict[str, Any]) -> dict[str, Any]:
    folder, _ = _load(app.root, body.get("slug"))
    slug, draft = folder.name, bool(body.get("draft"))

    def work(job: Any) -> dict[str, Any]:
        result = render_reel(app.root, slug, draft=draft, progress=job.set_progress, timeout=RENDER_TIMEOUT_S / 2)
        for w in result.warnings:
            job.write(f"warning: {w}")
        return result.as_dict()

    job = app.jobs.start("render", slug, work, RENDER_TIMEOUT_S)
    return {"ok": True, "job": job.view()}


@routes.post("/api/reel/agent")
def reel_agent(app: App, body: dict[str, Any]) -> dict[str, Any]:
    folder, _ = _load(app.root, body.get("slug"))
    agents.launch(app.root, str(body.get("agent", "claude")),
                  agents.prompt("revise", slug=folder.name, note=str(body.get("note", ""))))
    return {"ok": True}


@routes.post("/api/agent")
def new_with_agent(app: App, body: dict[str, Any]) -> dict[str, Any]:
    text = agents.prompt(str(body.get("task", "")), brief=str(body.get("brief", "")))
    agents.launch(app.root, str(body.get("agent", "claude")), text)
    return {"ok": True}


@routes.post("/api/reel/open")
def reel_open(app: App, body: dict[str, Any]) -> dict[str, Any]:
    folder, _ = _load(app.root, body.get("slug"))
    agents.open_path(folder / "out" if (folder / "out").is_dir() else folder)
    return {"ok": True}
```

In `reelcut/studio/app.py` change `PAGE_MODULES: tuple[str, ...] = ()` to:

```python
PAGE_MODULES: tuple[str, ...] = ("api_reels",)
```

- [ ] **Step 6: Write the Reels page**

Create `reelcut/studio/ui/reels.js`:

```js
"use strict";
(() => {
  const R = {
    list: [], agents: [], slug: localStorage.getItem("rs.reel") || "", detail: null, sig: "", built: false,
    safe: localStorage.getItem("rs.safe") === "1", pui: localStorage.getItem("rs.pui") !== "0",
    agent: localStorage.getItem("rs.agent") || "claude",
  };
  const NAMES = { claude: "Claude", codex: "Codex" };
  const view = () => $("#view-reels");

  function build() {
    view().innerHTML = `
      <aside class="list">
        <div class="row" style="padding:4px 4px 8px"><b>Reels</b><span class="spacer"></span><button id="reel-new">New reel…</button></div>
        <div id="reel-list"></div>
      </aside>
      <div class="stage" id="reel-stage"></div>
      <aside class="inspector" id="reel-inspector"></aside>
      <dialog id="reel-new-dialog">
        <h2>New reel</h2>
        <p class="muted small">The agent reads the AI brief (context pack), writes the spec, lints it and makes a draft render.</p>
        <label>What should it be about?</label>
        <textarea id="reel-brief" rows="4" placeholder="A 20 s hook-first reel about ..."></textarea>
        <div class="row" style="margin-top:12px" id="reel-new-agents"></div>
        <div class="row" style="margin-top:8px"><span class="spacer"></span><button id="reel-new-close" class="ghost">Close</button></div>
      </dialog>`;
    $("#reel-new").onclick = openNew;
    $("#reel-new-close").onclick = () => $("#reel-new-dialog").close();
    $("#reel-list").onclick = (e) => { const it = e.target.closest(".item"); if (it) select(it.dataset.slug); };
    R.built = true;
  }

  function agentButtons(label) {
    if (!R.agents.length) return '<span class="muted small">Install Claude Code or Codex to use this.</span>';
    return R.agents.map((a) => `<button data-agent="${esc(a)}" class="${a === R.agent ? "primary" : ""}">${esc(label)} ${esc(NAMES[a] || a)}</button>`).join("");
  }

  function rememberAgent(a) { R.agent = a; localStorage.setItem("rs.agent", a); }

  function openNew() {
    $("#reel-new-agents").innerHTML = agentButtons("Make it with");
    $$("#reel-new-agents button[data-agent]").forEach((b) => { b.onclick = () => busy(b, async () => {
      rememberAgent(b.dataset.agent);
      await post("/api/agent", { task: "new", agent: R.agent, brief: $("#reel-brief").value });
      $("#reel-new-dialog").close();
      toast(`${NAMES[R.agent] || R.agent} is starting in a terminal`);
    }); });
    $("#reel-new-dialog").showModal();
  }

  async function loadList() {
    const j = await api("/api/reels");
    R.list = j.reels;
    R.agents = j.agents;
    if (!R.list.some((r) => r.slug === R.slug)) R.slug = R.list.length ? R.list[0].slug : "";
    renderList();
  }

  function renderList() {
    const el = $("#reel-list");
    if (!R.list.length) {
      el.innerHTML = '<p class="muted small" style="padding:8px">No reels yet. Click “New reel…”, or ask Claude to write one into reels/&lt;slug&gt;/spec.json.</p>';
      return;
    }
    const plural = (n, w) => `${n} ${w}${n > 1 ? "s" : ""}`;
    el.innerHTML = R.list.map((r) => `
      <div class="item ${r.slug === R.slug ? "on" : ""}" data-slug="${esc(r.slug)}">
        <div class="thumb" style="${r.poster ? `background-image:url('${r.poster}')` : ""}"></div>
        <div style="min-width:0">
          <div class="t">${esc(r.title)}</div>
          <div class="s"><span class="badge ${esc(r.status)}">${esc(r.status)}</span>${r.stale ? ' <span class="warn">changed since render</span>' : ""}</div>
          <div class="s">${esc(r.platform)}${r.errors ? ` · <span class="err">${plural(r.errors, "error")}</span>` : ""}${r.warnings ? ` · <span class="warn">${plural(r.warnings, "warning")}</span>` : ""}</div>
        </div>
      </div>`).join("");
  }

  async function select(slug) {
    R.slug = slug;
    localStorage.setItem("rs.reel", slug);
    renderList();
    await loadDetail();
    renderStage();
    renderInspector();
  }

  async function loadDetail() {
    if (!R.slug) { R.detail = null; return; }
    try { R.detail = await api(`/api/reel?slug=${encodeURIComponent(R.slug)}`); }
    catch (e) { R.detail = { error: e.message }; }
  }

  function renderStage() {
    const d = R.detail, el = $("#reel-stage");
    if (!d) { el.innerHTML = '<div class="muted">Pick a reel.</div>'; return; }
    if (d.error) { el.innerHTML = `<div class="err" style="max-width:460px;white-space:pre-wrap">${esc(d.error)}</div>`; return; }
    const s = d.safe;
    el.innerHTML = `
      <div class="phone">
        ${d.video ? `<video id="reel-video" src="${d.video}" controls loop playsinline preload="metadata"></video>`
                  : '<div class="empty">Not rendered yet.<br>Render or Draft render to preview it.</div>'}
        <div class="pui" ${R.pui ? "" : "hidden"}>
          <div class="tag">${esc(d.platform)}</div>
          <div class="side"><i></i><i></i><i></i><i></i></div>
          <div class="who"><b>@you</b>${esc(d.spec.post.caption.slice(0, 90))}</div>
        </div>
        <div class="safe" ${R.safe ? "" : "hidden"} style="left:${s.left * 100}%;top:${s.top * 100}%;width:${(s.right - s.left) * 100}%;height:${(s.bottom - s.top) * 100}%"></div>
      </div>
      <div class="row">
        <label class="inline"><input type="checkbox" id="reel-pui" ${R.pui ? "checked" : ""}> Platform UI</label>
        <label class="inline"><input type="checkbox" id="reel-safe" ${R.safe ? "checked" : ""}> Safe zone</label>
        ${d.is_draft ? '<span class="badge">draft render</span>' : ""}
      </div>
      <div class="row">
        <button class="primary" id="reel-render">Render</button>
        <button id="reel-draft">Draft render</button>
        <button id="reel-open">Open folder</button>
      </div>
      <div class="progress" id="reel-progress" hidden><i></i></div>
      <div class="small muted" id="reel-progress-text"></div>`;
    $("#reel-pui").onchange = (e) => { R.pui = e.target.checked; localStorage.setItem("rs.pui", R.pui ? "1" : "0"); $(".pui", el).hidden = !R.pui; };
    $("#reel-safe").onchange = (e) => { R.safe = e.target.checked; localStorage.setItem("rs.safe", R.safe ? "1" : "0"); $(".safe", el).hidden = !R.safe; };
    $("#reel-render").onclick = (e) => render(false, e.currentTarget);
    $("#reel-draft").onclick = (e) => render(true, e.currentTarget);
    $("#reel-open").onclick = (e) => busy(e.currentTarget, () => post("/api/reel/open", { slug: R.slug }));
  }

  async function render(draft, btn) {
    const slug = R.slug;
    await busy(btn, async () => {
      const { job } = await post("/api/reel/render", { slug, draft });
      const bar = $("#reel-progress"), text = $("#reel-progress-text");
      bar.hidden = false;
      const done = await watchJob(job.id, (j) => {
        $("i", bar).style.width = `${Math.round(j.progress * 100)}%`;
        text.textContent = `${draft ? "Draft render" : "Render"} ${Math.round(j.progress * 100)}%`;
      });
      if (done.status === "done") {
        const n = (done.result.warnings || []).length;
        toast(`${draft ? "Draft" : "Render"} finished${n ? ` with ${n} warning${n > 1 ? "s" : ""}` : ""}`);
      } else {
        toast(done.message || "Render failed", true);
      }
      await refresh(true);
    });
  }

  function field(label, path, value, step = "0.1") {
    return `<div><label>${label}</label><input data-path="${path}" type="number" step="${step}" value="${esc(value ?? "")}"></div>`;
  }

  function reviseBlock() {
    return `<textarea id="reel-note" rows="3" placeholder="What should change? (blank: make the hook stronger, fix warnings)"></textarea>
      <div class="row" style="margin-top:8px" id="reel-agents">${agentButtons("Revise with")}</div>`;
  }

  function wireRevise() {
    $$("#reel-agents button[data-agent]").forEach((b) => { b.onclick = () => busy(b, async () => {
      rememberAgent(b.dataset.agent);
      await post("/api/reel/agent", { slug: R.slug, agent: R.agent, note: $("#reel-note").value });
      toast(`${NAMES[R.agent] || R.agent} is starting in a terminal`);
    }); });
  }

  function renderInspector() {
    const d = R.detail, el = $("#reel-inspector");
    if (!d) { el.innerHTML = ""; return; }
    if (d.error) { el.innerHTML = `<h2>Fix it with an agent</h2>${reviseBlock()}`; wireRevise(); return; }
    const s = d.spec;
    el.innerHTML = `
      <h2>${esc(d.title)}</h2>
      <div class="row small"><span class="badge ${esc(d.status)}">${esc(d.status)}</span>
        <span class="muted">${esc(d.slug)} · ${esc(d.platform)} · ${s.fps} fps · ${d.revisions} revision${d.revisions === 1 ? "" : "s"}</span></div>
      <h2>Problems</h2>
      ${d.issues.length ? d.issues.map((i) => `<div class="issue ${esc(i.level)}"><b>${esc(i.where)}</b>: ${esc(i.message)}</div>`).join("")
                        : '<div class="small ok">No problems.</div>'}
      ${s.captions.source === "words.json" ? `<div class="row" style="margin-top:8px"><button id="reel-transcribe">${d.has_words ? "Re-transcribe captions" : "Transcribe captions"}</button></div>` : ""}
      <h2>Post</h2>
      <label>Caption</label><textarea data-path="post.caption" rows="4">${esc(s.post.caption)}</textarea>
      <label>Hashtags</label><input data-path="post.hashtags" type="text" value="${esc(s.post.hashtags.join(" "))}">
      <div class="row" style="margin-top:8px"><button id="reel-copy">Copy caption</button></div>
      <h2>Texts</h2>
      ${s.texts.map((t, i) => `<div class="edit"><label>Text ${i + 1}</label><textarea data-path="texts.${i}.text" rows="2">${esc(t.text)}</textarea>
        <div class="grid3">${field("At (s)", `texts.${i}.at`, t.at)}${field("Duration", `texts.${i}.duration`, t.duration)}${field("Y (0–1)", `texts.${i}.y`, t.y, "0.01")}</div></div>`).join("")
        || '<div class="small muted">No texts.</div>'}
      <h2>Clips</h2>
      ${s.clips.map((c, i) => `<div class="edit"><div class="small"><b>${i + 1}.</b> ${esc(c.file)}</div>
        <div class="grid3">${field("Start", `clips.${i}.start`, c.start)}${field("End", `clips.${i}.end`, c.end)}${field("Speed", `clips.${i}.speed`, c.speed, "0.05")}</div></div>`).join("")
        || '<div class="small muted">No clips.</div>'}
      <h2>Revise with an agent</h2>
      ${reviseBlock()}`;
    $$("[data-path]", el).forEach((input) => input.addEventListener("change", () => save(input)));
    $("#reel-copy").onclick = () => copyText(d.caption_text).catch((e) => toast(e.message, true));
    const tr = $("#reel-transcribe");
    if (tr) tr.onclick = (e) => transcribe(e.currentTarget);
    wireRevise();
  }

  async function transcribe(btn) {
    const slug = R.slug;
    await busy(btn, async () => {
      const { job } = await post("/api/reel/transcribe", { slug, force: Boolean(R.detail && R.detail.has_words) });
      toast("Transcribing… this can take a minute");
      const done = await watchJob(job.id);
      if (done.status === "done") toast(`Captions ready: ${done.result.words} words`);
      else toast(done.message || "Transcription failed", true);
      await refresh(true);
    });
  }

  async function save(input) {
    let value = input.value;
    if (input.type === "number") {
      value = Number(value);
      if (!Number.isFinite(value)) { toast("That isn't a number", true); return; }
    }
    try {
      await post("/api/reel/patch", { slug: R.slug, path: input.dataset.path, value });
      toast("Saved");
    } catch (e) {
      toast(e.message, true);
    }
    await refresh(true);
  }

  async function refresh(force = false) {
    await loadList();
    const cur = R.list.find((r) => r.slug === R.slug);
    const sig = cur ? [cur.slug, cur.updated, cur.video, cur.status, cur.errors, cur.warnings].join("|") : "";
    const active = document.activeElement;
    const typing = active && active.closest && active.closest("#reel-inspector") && /INPUT|TEXTAREA/.test(active.tagName);
    const video = $("#reel-video");
    const playing = video && !video.paused;
    if (force || (sig !== R.sig && !typing && !playing)) {
      R.sig = sig;
      await loadDetail();
      renderStage();
      renderInspector();
    }
  }

  Pages.reels = {
    show() { if (!R.built) build(); refresh(true).catch((e) => toast(e.message, true)); },
    tick() { if (R.built) refresh().catch(() => {}); },
  };
})();
```

In `reelcut/studio/ui/index.html`, add after `<!-- page scripts -->`:

```html
<script src="/ui/reels.js"></script>
```

- [ ] **Step 7: Run the tests**

Run: `uv run pytest tests/test_studio_reels.py tests/test_studio_app.py tests/test_studio_ui.py -q`
Expected: all PASS.

- [ ] **Step 8: Look at it**

Run: `REELCUT_HOME=$(mktemp -d) timeout 5 uv run reelcut app --port 8799 || true`
Expected: prints `Reel Studio on http://127.0.0.1:8799/ ...` and exits after 5 s (timeout). (Manual check only; never against `~/ReelStudio` here.)

- [ ] **Step 9: Commit**

```bash
git add reelcut/studio/agents.py reelcut/studio/api_reels.py reelcut/studio/app.py reelcut/studio/ui tests/conftest.py tests/test_studio_reels.py
git commit -m "Reel Studio: Reels page with phone preview, safe zone, lint, quick edits saved with revisions, renders and agent buttons" -m "Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```

---

### Task 8: Settings, transcription, silences and the Media page

**Files:**
- Create: `reelcut/studio/settings.py`, `reelcut/studio/words.py`, `reelcut/studio/thumbs.py`, `reelcut/studio/api_media.py`, `reelcut/studio/ui/media.js`
- Modify: `reelcut/studio/commands.py` (`transcribe`, `silences`), `reelcut/studio/app.py` (`PAGE_MODULES`), `reelcut/studio/ui/index.html`
- Test: `tests/test_studio_media.py`

**Interfaces:**
- Consumes: `convert.to_project`, `probecache.cached_probe`, `spec.load_spec`, `workspace.*`, `core.timeline.clip_starts`, `routes.FileReply`, `agents.open_path`.
- Produces:
  - `settings.Channel(id, name)`, `settings.PostizSettings(base_url, api_key, channels: dict[Platform, Channel], tiktok_method, tiktok_privacy, youtube_privacy)`, `settings.Settings(postiz, default_platforms, slots, whisper_model, whisper_language)`, `settings.load_settings(root) -> Settings`, `settings.save_settings(root, settings)` (mode 600), `settings.settings_path(root)`, `settings.WHISPER_CANDIDATES`, `settings.discover_whisper_model() -> str | None`, `settings.whisper_model(settings) -> str | None`.
  - `words.TranscribeError(ValueError)`, `words.words_sidecar(path)`, `words.silences_sidecar(path)`, `words.whisper_args(model, wav, base, language, threads)`, `words.parse_whisper_json(data) -> list[dict]`, `words.transcribe_file(path, model, language="auto", *, run=subprocess.run, duration=None) -> list[dict]`, `words.transcribe_media(root, rel, settings, *, run=..., probe=None) -> Path`, `words.load_sidecar_words(path) -> list[dict]`, `words.map_words(project, sidecars: dict[str, list[dict]]) -> list[dict]`, `words.transcribe_reel(root, slug, settings, *, run=..., probe=None, progress=None, force=False) -> int`, `words.parse_silences(log, duration)`, `words.keep_ranges(silences, duration, min_keep=0.1)`, `words.find_silences(root, rel, threshold_db=-35.0, min_silence=0.4, *, run=..., probe=None) -> Path`.
  - Sidecar formats: `<file>.words.json` = `{"version":1,"source","model","words":[{"text","start","end"}]}` (source seconds); `<file>.silences.json` = `{"version":1,"source","threshold_db","min_silence","duration","silences":[[s,e]],"keep":[[s,e]]}`.
  - `thumbs.kind_of(path) -> "video"|"image"|"audio"|"other"`, `thumbs.thumb_path(root, media)`, `thumbs.make_thumb(root, media, *, run=subprocess.run) -> Path | None`.
  - Routes: `GET /api/media`, `GET /thumb?rel=`, `POST /api/media/transcribe {rel}`, `POST /api/media/silences {rel, threshold_db?, min_silence?}`, `POST /api/reel/transcribe {slug, force?}`, `POST /api/media/open`, `POST /api/settings/whisper {model, language}`.
  - CLI: `reelcut transcribe <slug|media file> [--force]`, `reelcut silences <media file> [--db -35] [--min 0.4]`.

- [ ] **Step 1: Write the failing tests**

Create `tests/test_studio_media.py`:

```python
import json
import shutil
import subprocess
from pathlib import Path

import pytest

from reelcut.cli import main
from reelcut.core.model import Clip, Project
from reelcut.studio import api_media, commands, settings as settings_mod, words
from reelcut.studio.settings import Settings, load_settings, save_settings, whisper_model
from reelcut.studio.thumbs import kind_of, make_thumb, thumb_path


# ── settings ──

def test_default_settings(studio):
    s = load_settings(studio)
    assert (s.slots, s.default_platforms, s.whisper_language) == (["09:00", "12:30", "19:00"], ["instagram"], "auto")
    assert s.postiz.base_url == "https://api.postiz.com/public/v1"


def test_settings_are_private(studio):
    s = load_settings(studio)
    s.postiz.api_key = "secret"
    save_settings(studio, s)
    path = studio / "settings.json"
    assert path.stat().st_mode & 0o777 == 0o600
    assert load_settings(studio).postiz.api_key == "secret"


@pytest.mark.parametrize("change", [{"slots": ["25:00"]}, {"slots": []}, {"whisper_language": "English!"},
                                    {"postiz": {"base_url": "http://example.com"}}, {"default_platforms": ["myspace"]}])
def test_bad_settings(change):
    with pytest.raises(ValueError):
        Settings.model_validate(change)


def test_slots_are_sorted_and_unique():
    assert Settings.model_validate({"slots": ["19:00", "09:00", "19:00"]}).slots == ["09:00", "19:00"]


def test_whisper_model_discovery(tmp_path, monkeypatch):
    first, second = tmp_path / "missing.bin", tmp_path / "ggml-base.en.bin"
    second.write_bytes(b"m")
    monkeypatch.setattr(settings_mod, "WHISPER_CANDIDATES", (str(first), str(second)))
    assert settings_mod.discover_whisper_model() == str(second)
    assert whisper_model(Settings()) == str(second)
    assert whisper_model(Settings(whisper_model="/my/model.bin")) == "/my/model.bin"
    monkeypatch.setattr(settings_mod, "WHISPER_CANDIDATES", (str(first),))
    assert whisper_model(Settings()) is None


# ── whisper ──

WHISPER_JSON = {"transcription": [
    {"offsets": {"from": 0, "to": 320}, "text": " Hello"},
    {"offsets": {"from": 320, "to": 330}, "text": ","},
    {"offsets": {"from": 330, "to": 400}, "text": " [BLANK_AUDIO]"},
    {"offsets": {"from": 400, "to": 800}, "text": " world"},
    {"offsets": {"from": 800, "to": 800}, "text": " "},
]}


def test_parse_whisper_json():
    assert words.parse_whisper_json(WHISPER_JSON) == [
        {"text": "Hello,", "start": 0.0, "end": 0.33}, {"text": "world", "start": 0.4, "end": 0.8}]


def test_whisper_args():
    args = words.whisper_args("/m/ggml-base.bin", "a.wav", "out", "auto", 4)
    assert args[:2] == ["whisper-cli", "-m"] and args[args.index("-l") + 1] == "auto"
    assert "-ml" in args and "-sow" in args and "-oj" in args and args[args.index("-of") + 1] == "out"
    en = words.whisper_args("/m/ggml-small.en.bin", "a.wav", "out", "auto", 4)
    assert en[en.index("-l") + 1] == "en"


class FakeRun:
    """Stands in for subprocess.run: ffmpeg succeeds, whisper writes WHISPER_JSON."""

    def __init__(self, whisper_code=0, stderr=""):
        self.calls = []
        self.whisper_code = whisper_code
        self.stderr = stderr

    def __call__(self, cmd, **kw):
        assert kw.get("timeout"), "every subprocess call needs a timeout"
        self.calls.append(cmd)
        if cmd[0] == "whisper-cli" and self.whisper_code == 0:
            Path(cmd[cmd.index("-of") + 1] + ".json").write_text(json.dumps(WHISPER_JSON))
        code = self.whisper_code if cmd[0] == "whisper-cli" else 0
        return subprocess.CompletedProcess(cmd, code, "", self.stderr)


@pytest.fixture
def ws(studio, media, tmp_path):
    shutil.copy(media["landscape"], studio / "media/landscape.mp4")
    shutil.copy(media["portrait"], studio / "media/portrait.mp4")
    shutil.copy(media["photo"], studio / "media/photo.png")
    model = tmp_path / "ggml-base.bin"
    model.write_bytes(b"m")
    s = load_settings(studio)
    save_settings(studio, s.model_copy(update={"whisper_model": str(model)}))
    return studio


def test_transcribe_media_writes_a_sidecar(ws):
    run = FakeRun()
    sidecar = words.transcribe_media(ws, "landscape.mp4", load_settings(ws), run=run)
    assert sidecar == ws / "media/landscape.mp4.words.json"
    data = json.loads(sidecar.read_text())
    assert (data["version"], data["source"], data["model"]) == (1, "landscape.mp4", "ggml-base.bin")
    assert [w["text"] for w in data["words"]] == ["Hello,", "world"]
    assert [c[0] for c in run.calls] == ["ffmpeg", "whisper-cli"]


def test_transcribe_needs_a_model(ws, monkeypatch):
    monkeypatch.setattr(settings_mod, "WHISPER_CANDIDATES", ())
    with pytest.raises(words.TranscribeError, match="No speech model"):
        words.transcribe_media(ws, "landscape.mp4", Settings(), run=FakeRun())


def test_transcribe_failure_is_reported(ws):
    with pytest.raises(words.TranscribeError, match="Transcription failed: bad model"):
        words.transcribe_media(ws, "landscape.mp4", load_settings(ws), run=FakeRun(whisper_code=1, stderr="bad model"))


def test_transcribe_refuses_silent_or_missing_media(ws):
    with pytest.raises(words.TranscribeError, match="no sound"):
        words.transcribe_media(ws, "photo.png", load_settings(ws), run=FakeRun())
    with pytest.raises(words.TranscribeError, match="doesn't exist"):
        words.transcribe_media(ws, "nope.mp4", load_settings(ws), run=FakeRun())


def test_map_words_follows_the_cut():
    a = Clip("/a.mp4", in_=1.0, out=3.0, source_duration=10.0, id="clip_0")
    b = Clip("/b.mp4", in_=0.0, out=4.0, speed=2.0, source_duration=10.0, id="clip_1")
    mute = Clip("/c.mp4", in_=0.0, out=1.0, audio=False, source_duration=10.0, id="clip_2")
    p = Project()
    p.clips.extend([a, b, mute])
    sidecars = {
        "/a.mp4": [{"text": "early", "start": 0.5, "end": 0.9}, {"text": "in", "start": 1.5, "end": 2.0},
                   {"text": "late", "start": 3.5, "end": 4.0}],
        "/b.mp4": [{"text": "fast", "start": 1.0, "end": 2.0}],
        "/c.mp4": [{"text": "muted", "start": 0.1, "end": 0.2}],
    }
    assert words.map_words(p, sidecars) == [
        {"text": "in", "start": 0.5, "end": 1.0}, {"text": "fast", "start": 2.5, "end": 3.0}]


def test_transcribe_reel(ws):
    folder = ws / "reels/demo"
    folder.mkdir(parents=True)
    (folder / "spec.json").write_text(json.dumps({
        "title": "Demo", "captions": {"source": "words.json"},
        "clips": [{"file": "landscape.mp4", "end": 2.0}, {"file": "portrait.mp4", "end": 2.0}]}))
    run = FakeRun()
    seen = []
    n = words.transcribe_reel(ws, "demo", load_settings(ws), run=run, progress=seen.append)
    data = json.loads((folder / "words.json").read_text())
    assert n == 4 and [w["start"] for w in data["words"]] == [0.0, 0.4, 2.0, 2.4]
    assert seen and len([c for c in run.calls if c[0] == "whisper-cli"]) == 2
    run2 = FakeRun()
    words.transcribe_reel(ws, "demo", load_settings(ws), run=run2)
    assert run2.calls == []  # sidecars are reused
    words.transcribe_reel(ws, "demo", load_settings(ws), run=run2, force=True)
    assert len(run2.calls) == 4


def test_transcribe_reel_without_sound(ws):
    folder = ws / "reels/demo"
    folder.mkdir(parents=True)
    (folder / "spec.json").write_text(json.dumps({"title": "Demo", "clips": [{"file": "photo.png", "end": 2.0}]}))
    with pytest.raises(words.TranscribeError, match="no sound"):
        words.transcribe_reel(ws, "demo", load_settings(ws), run=FakeRun())


# ── silences ──

LOG = """[silencedetect @ 0x1] silence_start: 0.5
[silencedetect @ 0x1] silence_end: 1.25 | silence_duration: 0.75
[silencedetect @ 0x1] silence_start: 3.6
"""


def test_parse_silences_and_keep_ranges():
    silences = words.parse_silences(LOG, 4.0)
    assert silences == [(0.5, 1.25), (3.6, 4.0)]
    assert words.keep_ranges(silences, 4.0) == [(0.0, 0.5), (1.25, 3.6)]
    assert words.keep_ranges([(0.0, 0.05)], 1.0) == [(0.05, 1.0)]


def test_find_silences_writes_a_sidecar(ws):
    run = FakeRun(stderr=LOG)
    sidecar = words.find_silences(ws, "landscape.mp4", run=run)
    data = json.loads(sidecar.read_text())
    assert data["silences"][0] == [0.5, 1.25] and data["silences"][1][0] == 3.6  # runs to the file's end
    assert data["keep"] == [[0.0, 0.5], [1.25, 3.6]]
    assert "silencedetect=n=-35dB:d=0.4" in " ".join(run.calls[0])


# ── thumbnails ──

def test_kinds():
    assert [kind_of(Path(n)) for n in ("a.MP4", "b.png", "c.m4a", "d.txt")] == ["video", "image", "audio", "other"]


def test_thumbnail_is_made_once(ws):
    out = make_thumb(ws, ws / "media/photo.png")
    assert out == thumb_path(ws, ws / "media/photo.png") and out.read_bytes()[:2] == b"\xff\xd8"
    assert make_thumb(ws, ws / "media/photo.png", run=lambda *a, **k: pytest.fail("made twice")) == out
    assert make_thumb(ws, ws / "media/landscape.mp4.words.json") is None


# ── API ──

def test_media_list(ws, client):
    (ws / "media/landscape.mp4.words.json").write_text(json.dumps({"version": 1, "words": [{"text": "hi", "start": 0, "end": 1}]}))
    (ws / "media/.hidden.mp4").write_bytes(b"x")
    status, data = client.get("/api/media")
    assert status == 200
    files = {f["rel"]: f for f in data["files"]}
    assert set(files) == {"landscape.mp4", "portrait.mp4", "photo.png"}
    assert files["landscape.mp4"]["words"] == {"count": 1, "preview": "hi"}
    assert files["landscape.mp4"]["duration"] == pytest.approx(4.0, abs=0.1)
    assert files["photo.png"]["thumb"] == "/thumb?rel=photo.png"
    assert data["model_in_use"].endswith("ggml-base.bin")


def test_thumb_route(ws, client):
    status, body = client.get("/thumb?rel=photo.png")
    assert status == 200 and body[:2] == b"\xff\xd8"
    assert client.get("/thumb?rel=../settings.json")[0] == 400


def test_transcribe_routes(ws, client, monkeypatch):
    side = ws / "media/landscape.mp4.words.json"

    def fake_media(root, rel, settings):
        side.write_text(json.dumps({"version": 1, "words": [{"text": "a", "start": 0, "end": 1}]}))
        return side

    monkeypatch.setattr(api_media, "transcribe_media", fake_media)
    job = client.wait_job(client.post("/api/media/transcribe", {"rel": "landscape.mp4"})[1]["job"]["id"])
    assert job["status"] == "done" and job["result"]["words"] == 1
    assert client.post("/api/media/transcribe", {"rel": "../x"})[0] == 400

    (ws / "reels/demo").mkdir(parents=True)
    (ws / "reels/demo/spec.json").write_text(json.dumps({"title": "Demo"}))
    monkeypatch.setattr(api_media, "transcribe_reel", lambda root, slug, settings, progress, force: 7)
    job = client.wait_job(client.post("/api/reel/transcribe", {"slug": "demo"})[1]["job"]["id"])
    assert job["result"]["words"] == 7


def test_silences_route(ws, client, monkeypatch):
    side = ws / "media/landscape.mp4.silences.json"
    side.write_text(json.dumps({"silences": [[0, 1]], "keep": [[1, 4]]}))
    monkeypatch.setattr(api_media, "find_silences", lambda root, rel, threshold_db, min_silence: side)
    job = client.wait_job(client.post("/api/media/silences", {"rel": "landscape.mp4"})[1]["job"]["id"])
    assert job["result"]["silences"] == 1
    assert client.post("/api/media/silences", {"rel": "landscape.mp4", "threshold_db": 10})[0] == 400


def test_whisper_setting_route(ws, client, tmp_path):
    assert client.post("/api/settings/whisper", {"model": str(tmp_path / "nope.bin")})[0] == 400
    model = tmp_path / "ggml-small.en.bin"
    model.write_bytes(b"m")
    status, data = client.post("/api/settings/whisper", {"model": str(model), "language": "en"})
    assert status == 200 and data["model_in_use"] == str(model)
    assert load_settings(ws).whisper_language == "en"


# ── CLI ──

def test_cli_transcribe_and_silences(ws, monkeypatch, capsys, tmp_path):
    (ws / "reels/demo").mkdir(parents=True)
    (ws / "reels/demo/spec.json").write_text(json.dumps({"title": "Demo"}))
    monkeypatch.setattr(commands, "transcribe_reel", lambda root, slug, settings, force: 3)
    assert main(["transcribe", "demo"]) == 0
    assert "3 words" in capsys.readouterr().out
    monkeypatch.setattr(commands, "transcribe_media", lambda root, rel, settings: ws / "media" / f"{rel}.words.json")
    assert main(["transcribe", str(ws / "media/landscape.mp4")]) == 0
    assert "landscape.mp4.words.json" in capsys.readouterr().out
    outside = tmp_path / "outside.mp4"
    outside.write_bytes(b"x")
    assert main(["transcribe", str(outside)]) == 1
    assert "not inside" in capsys.readouterr().err
    monkeypatch.setattr(commands, "find_silences", lambda root, rel, threshold_db, min_silence: ws / "media/x.silences.json")
    assert main(["silences", "landscape.mp4", "--db", "-40"]) == 0


@pytest.mark.slow
def test_real_whisper_runs(ws, media):
    model = settings_mod.discover_whisper_model()
    if not shutil.which("whisper-cli") or not model:
        pytest.skip("whisper-cli or a model is missing")
    s = load_settings(ws).model_copy(update={"whisper_model": model})
    sidecar = words.transcribe_media(ws, "landscape.mp4", s)
    assert isinstance(json.loads(sidecar.read_text())["words"], list)  # a sine tone: words may be empty
```

- [ ] **Step 2: Run them to see them fail**

Run: `uv run pytest tests/test_studio_media.py -m "not slow" -q`
Expected: FAIL with `ImportError` (no `reelcut.studio.settings`).

- [ ] **Step 3: Write the settings module**

Create `reelcut/studio/settings.py`:

```python
"""Reel Studio settings: settings.json in the workspace, mode 600 (it holds the Postiz API key)."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from .spec import Platform
from .workspace import atomic_write

# whisper-cli has no model search of its own; these are checked in order when the setting is empty.
WHISPER_CANDIDATES: tuple[str, ...] = (
    "~/.local/share/reelcut/models/ggml-base.bin",  # multilingual: the old app's model (Hinglish reels)
    "~/.local/share/reelcut/models/ggml-small.en.bin",
    "~/.local/share/reelcut/models/ggml-base.en.bin",
    "~/.local/share/voxtype/models/ggml-base.en.bin",
    "~/.local/share/whisper.cpp/models/ggml-base.en.bin",
    "~/.cache/whisper/ggml-base.en.bin",
    "/usr/share/whisper.cpp/models/ggml-base.en.bin",
)
_SLOT = re.compile(r"([01]\d|2[0-3]):[0-5]\d")


class Channel(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str = Field(min_length=1)
    name: str = ""


class PostizSettings(BaseModel):
    model_config = ConfigDict(extra="forbid")

    base_url: str = "https://api.postiz.com/public/v1"
    api_key: str = ""
    channels: dict[Platform, Channel] = Field(default_factory=dict)
    # UPLOAD = lands in your TikTok inbox as a draft (add a trending sound, then publish).
    tiktok_method: Literal["UPLOAD", "DIRECT_POST"] = "UPLOAD"
    tiktok_privacy: Literal["PUBLIC_TO_EVERYONE", "MUTUAL_FOLLOW_FRIENDS", "FOLLOWER_OF_CREATOR", "SELF_ONLY"] = (
        "PUBLIC_TO_EVERYONE")
    youtube_privacy: Literal["public", "unlisted", "private"] = "public"

    @field_validator("base_url")
    @classmethod
    def _url(cls, v: str) -> str:
        v = v.strip().rstrip("/")
        if not v.startswith(("https://", "http://localhost", "http://127.0.0.1")):
            raise ValueError("the Postiz URL must be https (or localhost for self-hosted)")
        return v


class Settings(BaseModel):
    model_config = ConfigDict(extra="ignore")

    postiz: PostizSettings = Field(default_factory=PostizSettings)
    default_platforms: list[Platform] = Field(default_factory=lambda: ["instagram"])
    slots: list[str] = Field(default_factory=lambda: ["09:00", "12:30", "19:00"])
    whisper_model: str = ""  # empty = discover (WHISPER_CANDIDATES)
    whisper_language: str = "auto"

    @field_validator("slots")
    @classmethod
    def _slots(cls, v: list[str]) -> list[str]:
        v = sorted({s.strip() for s in v})
        if not v:
            raise ValueError("keep at least one posting time")
        for s in v:
            if not _SLOT.fullmatch(s):
                raise ValueError(f"posting time {s!r} must be HH:MM")
        return v

    @field_validator("whisper_language")
    @classmethod
    def _language(cls, v: str) -> str:
        v = v.strip().lower() or "auto"
        if not re.fullmatch(r"auto|[a-z]{2,3}", v):
            raise ValueError("language must be auto or a code like en, hi")
        return v


def settings_path(root: Path) -> Path:
    return root / "settings.json"


def load_settings(root: Path) -> Settings:
    path = settings_path(root)
    if not path.exists():
        return Settings()
    return Settings.model_validate_json(path.read_text(encoding="utf-8"))


def save_settings(root: Path, settings: Settings) -> None:
    settings = Settings.model_validate(settings.model_dump())
    atomic_write(settings_path(root), settings.model_dump_json(indent=2) + "\n", mode=0o600)


def discover_whisper_model() -> str | None:
    for candidate in WHISPER_CANDIDATES:
        path = Path(candidate).expanduser()
        if path.is_file():
            return str(path)
    return None


def whisper_model(settings: Settings) -> str | None:
    return settings.whisper_model.strip() or discover_whisper_model()
```

- [ ] **Step 4: Write the words module**

Create `reelcut/studio/words.py`:

```python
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
        text = str(seg.get("text", "")).strip()
        if not text or _NOISE.fullmatch(text):
            continue
        offsets = seg.get("offsets") or {}
        start = float(offsets.get("from", 0)) / 1000
        end = max(float(offsets.get("to", 0)) / 1000, start)
        if _PUNCT.fullmatch(text) and out:  # punctuation token: glue it onto the word before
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
    except OSError as e:
        raise TranscribeError(f"Couldn't run the transcription ({e}); install whisper-cpp") from None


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
        raise TranscribeError("none of this reel's clips has sound")
    sidecars = {}
    for n, path in enumerate(audible):
        side = words_sidecar(Path(path))
        if force or not side.is_file():
            transcribe_media(root, media_rel(root, Path(path)), settings, run=run, probe=probe)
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
```

- [ ] **Step 5: Write the thumbnails module**

Create `reelcut/studio/thumbs.py`:

```python
"""Small JPG thumbnails of media files for the Media page, cached in .cache/thumbs/ by file version."""

from __future__ import annotations

import hashlib
import subprocess
from collections.abc import Callable
from pathlib import Path

THUMB_TIMEOUT_S = 30
VIDEO = {".mp4", ".mov", ".mkv", ".webm", ".m4v", ".avi"}
IMAGE = {".png", ".jpg", ".jpeg", ".webp", ".gif", ".bmp"}
AUDIO = {".m4a", ".mp3", ".wav", ".aac", ".flac", ".ogg", ".opus"}


def kind_of(path: Path) -> str:
    ext = path.suffix.lower()
    return "video" if ext in VIDEO else "image" if ext in IMAGE else "audio" if ext in AUDIO else "other"


def thumb_path(root: Path, media: Path) -> Path:
    st = media.stat()
    key = f"{media.resolve()}|{st.st_mtime_ns}|{st.st_size}".encode()
    return root / ".cache/thumbs" / f"{hashlib.sha1(key).hexdigest()}.jpg"


def make_thumb(root: Path, media: Path, *, run: Callable[..., subprocess.CompletedProcess] = subprocess.run) -> Path | None:
    kind = kind_of(media)
    if kind not in ("video", "image") or not media.is_file():
        return None
    out = thumb_path(root, media)
    if out.is_file():
        return out
    out.parent.mkdir(parents=True, exist_ok=True)
    for seek in ((["-ss", "0.5"], []) if kind == "video" else ([],)):  # very short videos have no frame at 0.5 s
        try:
            r = run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-nostdin", "-y", *seek, "-i", str(media),
                     "-frames:v", "1", "-vf", "scale=200:-2", "-q:v", "4", str(out)],
                    capture_output=True, timeout=THUMB_TIMEOUT_S)
        except (OSError, subprocess.TimeoutExpired):
            return None
        if r.returncode == 0 and out.is_file():
            return out
    return None
```

- [ ] **Step 6: Write the Media API**

Create `reelcut/studio/api_media.py`:

```python
"""Media page API: files in media/, thumbnails, transcription and silences in the background, the speech model."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any
from urllib.parse import quote

from ..media import MediaError
from . import agents, routes
from .probecache import cached_probe
from .routes import App, FileReply
from .settings import Settings, discover_whisper_model, load_settings, save_settings, whisper_model
from .thumbs import kind_of, make_thumb
from .words import (find_silences, load_sidecar_words, silences_sidecar, transcribe_media, transcribe_reel,
                    words_sidecar)
from .workspace import check_slug, media_path, media_rel, reel_dir

TRANSCRIBE_TIMEOUT_S = 1800
SILENCES_TIMEOUT_S = 600
SIDECARS = (".words.json", ".silences.json")


def media_files(root: Path) -> list[Path]:
    base = root / "media"
    out = []
    for p in sorted(base.rglob("*")):
        rel = p.relative_to(base)
        if p.is_file() and not any(part.startswith(".") for part in rel.parts) and not p.name.endswith(SIDECARS):
            out.append(p)
    return out


def _file_item(root: Path, p: Path) -> dict[str, Any]:
    kind, rel = kind_of(p), media_rel(root, p)
    item: dict[str, Any] = {"rel": rel, "kind": kind, "size": p.stat().st_size, "duration": None, "width": None,
                            "height": None, "words": None, "silences": None,
                            "thumb": f"/thumb?rel={quote(rel)}" if kind in ("video", "image") else None}
    if kind in ("video", "audio", "image"):
        try:
            info = cached_probe(str(p))
            item.update(duration=None if kind == "image" else round(info.duration, 3),
                        width=info.width or None, height=info.height or None)
        except MediaError:
            item["error"] = "unreadable"
    side = words_sidecar(p)
    if side.is_file():
        try:
            found = load_sidecar_words(side)
            item["words"] = {"count": len(found), "preview": " ".join(w["text"] for w in found[:40])}
        except (OSError, ValueError, KeyError, TypeError):
            item["words"] = {"count": 0, "preview": "(unreadable words file)"}
    side = silences_sidecar(p)
    if side.is_file():
        try:
            data = json.loads(side.read_text(encoding="utf-8"))
            item["silences"] = {"count": len(data.get("silences", [])), "keep": len(data.get("keep", []))}
        except (OSError, ValueError):
            pass
    return item


@routes.get("/api/media")
def list_media(app: App, query: dict[str, str]) -> dict[str, Any]:
    s = load_settings(app.root)
    return {"ok": True, "root": str(app.root / "media"), "files": [_file_item(app.root, p) for p in media_files(app.root)],
            "whisper_model": s.whisper_model, "whisper_language": s.whisper_language,
            "model_in_use": whisper_model(s), "discovered": discover_whisper_model()}


@routes.get("/thumb")
def thumb(app: App, query: dict[str, str]) -> FileReply:
    path = media_path(app.root, query.get("rel", ""))
    out = make_thumb(app.root, path) if path.is_file() else None
    if out is None:
        raise ValueError("no thumbnail for this file")
    return FileReply(out, "image/jpeg")


def _existing(app: App, rel: object) -> str:
    rel = str(rel or "")
    if not media_path(app.root, rel).is_file():
        raise ValueError(f"media/{rel} doesn't exist")
    return rel


@routes.post("/api/media/transcribe")
def media_transcribe(app: App, body: dict[str, Any]) -> dict[str, Any]:
    rel = _existing(app, body.get("rel"))

    def work(job: Any) -> dict[str, Any]:
        n = len(load_sidecar_words(transcribe_media(app.root, rel, load_settings(app.root))))
        return {"ok": True, "words": n, "message": f"{n} words"}

    return {"ok": True, "job": app.jobs.start("transcribe", rel, work, TRANSCRIBE_TIMEOUT_S).view()}


@routes.post("/api/media/silences")
def media_silences(app: App, body: dict[str, Any]) -> dict[str, Any]:
    rel = _existing(app, body.get("rel"))
    threshold, least = float(body.get("threshold_db", -35.0)), float(body.get("min_silence", 0.4))
    if not -80 <= threshold <= -5 or not 0.1 <= least <= 5:
        raise ValueError("threshold must be -80..-5 dB and the shortest silence 0.1..5 s")

    def work(job: Any) -> dict[str, Any]:
        side = find_silences(app.root, rel, threshold_db=threshold, min_silence=least)
        n = len(json.loads(side.read_text(encoding="utf-8"))["silences"])
        return {"ok": True, "silences": n, "message": f"{n} silences"}

    return {"ok": True, "job": app.jobs.start("silences", rel, work, SILENCES_TIMEOUT_S).view()}


@routes.post("/api/reel/transcribe")
def reel_transcribe(app: App, body: dict[str, Any]) -> dict[str, Any]:
    slug = check_slug(body.get("slug"))
    if not (reel_dir(app.root, slug) / "spec.json").is_file():
        raise ValueError(f"there is no reel named {slug}")
    force = bool(body.get("force"))

    def work(job: Any) -> dict[str, Any]:
        n = transcribe_reel(app.root, slug, load_settings(app.root), progress=job.set_progress, force=force)
        return {"ok": True, "words": n, "message": f"{n} words"}

    return {"ok": True, "job": app.jobs.start("transcribe", f"reel:{slug}", work, TRANSCRIBE_TIMEOUT_S).view()}


@routes.post("/api/media/open")
def media_open(app: App, body: dict[str, Any]) -> dict[str, Any]:
    agents.open_path(app.root / "media")
    return {"ok": True}


@routes.post("/api/settings/whisper")
def whisper_setting(app: App, body: dict[str, Any]) -> dict[str, Any]:
    model = str(body.get("model", "")).strip()
    if model and not Path(model).expanduser().is_file():
        raise ValueError(f"{model} doesn't exist")
    with app.lock:
        s = load_settings(app.root)
        s = Settings.model_validate({**s.model_dump(), "whisper_model": str(Path(model).expanduser()) if model else "",
                                     "whisper_language": str(body.get("language", s.whisper_language))})
        save_settings(app.root, s)
    return {"ok": True, "model_in_use": whisper_model(s)}
```

In `reelcut/studio/app.py` set:

```python
PAGE_MODULES: tuple[str, ...] = ("api_reels", "api_media")
```

- [ ] **Step 7: Add the CLI commands**

In `reelcut/studio/commands.py` add imports:

```python
from .settings import load_settings
from .words import find_silences, media_rel_of, transcribe_media, transcribe_reel
```

Add to `add_parsers`:

```python
    p = sub.add_parser("transcribe", help="word timestamps with whisper-cli: a reel (reels/<slug>/words.json) or a media file")
    p.add_argument("target", help="a reel name, or a file in media/")
    p.add_argument("--force", action="store_true", help="re-transcribe media that already has words")

    p = sub.add_parser("silences", help="find silences in a media file (writes <file>.silences.json)")
    p.add_argument("file")
    p.add_argument("--db", type=float, default=-35.0, help="silence threshold in dB")
    p.add_argument("--min", type=float, default=0.4, help="shortest silence in seconds")
```

Add handlers and register them in `COMMANDS` (`"transcribe": cmd_transcribe, "silences": cmd_silences`):

```python
def cmd_transcribe(args: argparse.Namespace) -> int:
    root = workspace.ensure()
    settings = load_settings(root)
    if workspace.SLUG.fullmatch(args.target) and (root / "reels" / args.target / "spec.json").is_file():
        n = transcribe_reel(root, args.target, settings, force=args.force)
        print(f"Wrote reels/{args.target}/words.json ({n} words)")
    else:
        print(transcribe_media(root, media_rel_of(root, args.target), settings))
    return 0


def cmd_silences(args: argparse.Namespace) -> int:
    root = workspace.ensure()
    print(find_silences(root, media_rel_of(root, args.file), threshold_db=args.db, min_silence=args.min))
    return 0
```

The `transcribe_reel` / `transcribe_media` calls above pass `settings` positionally and `force` by keyword, matching the test's monkeypatched lambdas (`lambda root, slug, settings, force`, `lambda root, rel, settings`).

- [ ] **Step 8: Write the Media page**

Create `reelcut/studio/ui/media.js`:

```js
"use strict";
(() => {
  const M = { data: null, built: false, sig: "" };
  const view = () => $("#view-media");
  const size = (n) => (n > 1e9 ? `${(n / 1e9).toFixed(1)} GB` : n > 1e6 ? `${(n / 1e6).toFixed(1)} MB` : `${Math.max(1, Math.round(n / 1e3))} kB`);

  function build() {
    view().innerHTML = `<div class="page">
      <div class="row"><b>Media</b><span class="muted small" id="media-root"></span><span class="spacer"></span>
        <button id="media-open">Open folder</button><button id="media-refresh">Refresh</button></div>
      <div class="card" style="margin:12px 0">
        <div class="row"><b class="small">Speech model</b><span class="muted small" id="media-model-note"></span></div>
        <div class="row" style="margin-top:6px">
          <input id="media-model" placeholder="Path to a whisper.cpp ggml-*.bin model (blank: find one)" style="flex:1">
          <input id="media-lang" style="width:90px" placeholder="auto"><button id="media-model-save">Save</button></div>
      </div>
      <table><thead><tr><th></th><th>File</th><th>Kind</th><th class="num">Length</th><th class="num">Size</th><th class="num">Words</th><th class="num">Silences</th><th></th></tr></thead>
        <tbody id="media-rows"></tbody></table>
      <p class="muted small" id="media-empty" hidden>Put clips, music and images in the media folder (any subfolders), then Refresh.</p>
    </div>`;
    $("#media-open").onclick = (e) => busy(e.currentTarget, () => post("/api/media/open"));
    $("#media-refresh").onclick = () => load(true).catch((e) => toast(e.message, true));
    $("#media-model-save").onclick = (e) => busy(e.currentTarget, async () => {
      const j = await post("/api/settings/whisper", { model: $("#media-model").value, language: $("#media-lang").value || "auto" });
      toast(j.model_in_use ? `Using ${j.model_in_use}` : "No speech model found", !j.model_in_use);
      await load(true);
    });
    $("#media-rows").onclick = (e) => { const b = e.target.closest("button[data-act]"); if (b) act(b); };
    M.built = true;
  }

  async function load(force = false) {
    const d = await api("/api/media");
    const sig = JSON.stringify([d.files, d.model_in_use]);
    if (!force && sig === M.sig) return;
    M.sig = sig;
    M.data = d;
    render();
  }

  function render() {
    const d = M.data;
    $("#media-root").textContent = d.root;
    if (document.activeElement !== $("#media-model")) $("#media-model").value = d.whisper_model;
    if (document.activeElement !== $("#media-lang")) $("#media-lang").value = d.whisper_language;
    $("#media-model-note").innerHTML = d.model_in_use ? `using ${esc(d.model_in_use)}` : '<span class="err">no model found: install one or set the path</span>';
    $("#media-empty").hidden = d.files.length > 0;
    $("#media-rows").innerHTML = d.files.map((f) => `<tr>
      <td>${f.thumb ? `<img class="mthumb" loading="lazy" src="${esc(f.thumb)}" alt="">` : '<div class="mthumb"></div>'}</td>
      <td><b>${esc(f.rel)}</b>${f.words ? `<div class="small muted" style="max-width:420px">${esc(f.words.preview)}${f.words.count > 40 ? "…" : ""}</div>` : ""}${f.error ? '<div class="small err">unreadable</div>' : ""}</td>
      <td>${esc(f.kind)}</td>
      <td class="num">${f.duration ? esc(fmtSeconds(f.duration)) : ""}</td>
      <td class="num">${size(f.size)}</td>
      <td class="num">${f.words ? f.words.count : ""}</td>
      <td class="num">${f.silences ? f.silences.count : ""}</td>
      <td><div class="row">${f.kind === "video" || f.kind === "audio" ? `<button data-act="transcribe" data-rel="${esc(f.rel)}">${f.words ? "Re-transcribe" : "Transcribe"}</button><button data-act="silences" data-rel="${esc(f.rel)}">Find silences</button>` : ""}</div></td>
    </tr>`).join("");
  }

  async function act(btn) {
    const rel = btn.dataset.rel, what = btn.dataset.act;
    await busy(btn, async () => {
      const { job } = await post(`/api/media/${what}`, { rel });
      toast(what === "transcribe" ? `Transcribing ${rel}…` : `Finding silences in ${rel}…`);
      const done = await watchJob(job.id);
      if (done.status === "done") toast(`${rel}: ${done.message}`);
      else toast(done.message || "Failed", true);
      await load(true);
    });
  }

  Pages.media = {
    show() { if (!M.built) build(); load(true).catch((e) => toast(e.message, true)); },
    tick() { if (M.built) load().catch(() => {}); },
  };
})();
```

In `reelcut/studio/ui/index.html`, add after the reels script tag:

```html
<script src="/ui/media.js"></script>
```

- [ ] **Step 9: Run the tests**

Run: `uv run pytest tests/test_studio_media.py tests/test_studio_ui.py -m "not slow" -q`
Expected: all PASS.
Run: `uv run pytest tests/test_studio_media.py -m slow -q`
Expected: PASS (or SKIP when whisper-cli or a model is missing).

- [ ] **Step 10: Commit**

```bash
git add reelcut/studio/settings.py reelcut/studio/words.py reelcut/studio/thumbs.py reelcut/studio/api_media.py reelcut/studio/commands.py reelcut/studio/app.py reelcut/studio/ui tests/test_studio_media.py
git commit -m "Reel Studio: settings, whisper word timestamps mapped onto the reel, silences, and the Media page" -m "Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```

---

### Task 9: Postiz client for video posts (tested only against recorded responses)

**Files:**
- Create: `reelcut/studio/postiz.py`
- Create: `tests/fixtures/postiz/integrations.json`, `tests/fixtures/postiz/upload.json`, `tests/fixtures/postiz/posts.json`
- Test: `tests/test_studio_postiz.py`

**Interfaces:**
- Consumes: `settings.PostizSettings`, `settings.Channel`.
- Produces:
  - `postiz.PostizError(ValueError)` (so the server answers 400 with its message), `postiz.Transport = Callable[[urllib.request.Request, float], bytes]`, `postiz.urlopen_transport(req, timeout) -> bytes`.
  - `postiz.Client(cfg, transport=None)` with `integrations() -> list[dict(id, name, identifier, platform, picture, disabled)]`, `upload(file: Path) -> {"id", "path"}`, `create(payload) -> list[{"id", "integration"}]`, `delete(post_id) -> None` (404 counts as done).
  - `postiz.to_utc_iso(local_when: str) -> str`, `postiz.provider_settings(platform, cfg, title) -> dict`, `postiz.build_post(cfg, platforms, when, caption, title, media, first_comment=None, now=False) -> dict`, `postiz.schedule_reel(client, video, platforms, caption, title, when, *, first_comment=None, now=False, clock=None) -> list[{"id", "integration", "platform"}]`.
  - Timeouts: 60 s per request, 600 s for the upload.

- [ ] **Step 1: Record the responses**

These follow the shapes in the Postiz public API docs (`GET /integrations`, `POST /upload`, `POST /posts`); ids are made up.

Create `tests/fixtures/postiz/integrations.json`:

```json
[
  {"id": "int-tt-1", "name": "My TikTok", "identifier": "tiktok", "picture": "https://cdn.example/tt.png", "disabled": false, "profile": "me", "customer": null},
  {"id": "int-ig-1", "name": "My Instagram", "identifier": "instagram-standalone", "picture": null, "disabled": false},
  {"id": "int-yt-1", "name": "My Channel", "identifier": "youtube", "picture": null, "disabled": false},
  {"id": "int-fb-1", "name": "My Page", "identifier": "facebook", "picture": null, "disabled": true},
  {"id": "int-x-1", "name": "Me on X", "identifier": "x", "picture": null, "disabled": false}
]
```

Create `tests/fixtures/postiz/upload.json`:

```json
{"id": "up-123", "name": "reel.mp4", "path": "https://uploads.postiz.com/2026/12/06/reel.mp4", "organizationId": "org-1", "createdAt": "2026-12-06T18:00:00.000Z", "updatedAt": "2026-12-06T18:00:00.000Z"}
```

Create `tests/fixtures/postiz/posts.json`:

```json
[{"postId": "post-tt-1", "integration": "int-tt-1"}, {"postId": "post-yt-1", "integration": "int-yt-1"}]
```

- [ ] **Step 2: Write the failing tests**

Create `tests/test_studio_postiz.py`:

```python
import datetime as dt
import io
import json
import os
import time
import urllib.error
from pathlib import Path

import pytest

from reelcut.studio import postiz
from reelcut.studio.postiz import Client, PostizError, build_post, schedule_reel, to_utc_iso
from reelcut.studio.settings import Channel, PostizSettings

FIX = Path(__file__).parent / "fixtures/postiz"


def recorded(name):
    return (FIX / name).read_bytes()


class Recorder:
    """A fake transport: returns recorded bodies in order and remembers every request."""

    def __init__(self, *responses):
        self.responses = list(responses)
        self.requests = []

    def __call__(self, req, timeout):
        self.requests.append({"method": req.get_method(), "url": req.full_url, "timeout": timeout, "body": req.data,
                              "headers": {k.lower(): v for k, v in req.header_items()}})
        r = self.responses.pop(0)
        if isinstance(r, Exception):
            raise r
        return r


def http_error(code, body=b'{"msg": "nope"}'):
    return urllib.error.HTTPError("https://api.postiz.com/public/v1/x", code, "err", {}, io.BytesIO(body))


CFG = PostizSettings(api_key="key-1234", channels={"tiktok": Channel(id="int-tt-1", name="My TikTok"),
                                                   "youtube": Channel(id="int-yt-1", name="My Channel")})
WHEN = "2030-01-02T09:00"
FIXED_NOW = lambda: dt.datetime(2026, 12, 6, 12, 0)  # noqa: E731


@pytest.fixture
def video(tmp_path):
    p = tmp_path / "reel.mp4"
    p.write_bytes(b"\x00\x00\x00\x18ftypmp42 fake video")
    return p


def test_integrations(monkeypatch):
    rec = Recorder(recorded("integrations.json"))
    chans = Client(CFG, rec).integrations()
    assert [(c["id"], c["platform"]) for c in chans] == [
        ("int-tt-1", "tiktok"), ("int-ig-1", "instagram"), ("int-yt-1", "youtube"), ("int-fb-1", "facebook"),
        ("int-x-1", None)]
    assert chans[3]["disabled"] is True
    req = rec.requests[0]
    assert (req["method"], req["url"], req["timeout"]) == ("GET", "https://api.postiz.com/public/v1/integrations", 60)
    assert req["headers"]["authorization"] == "key-1234"  # the raw key, no "Bearer"


def test_upload_is_multipart_with_a_long_timeout(video):
    rec = Recorder(recorded("upload.json"))
    assert Client(CFG, rec).upload(video) == {"id": "up-123", "path": "https://uploads.postiz.com/2026/12/06/reel.mp4"}
    req = rec.requests[0]
    assert req["timeout"] == 600 and req["headers"]["content-type"].startswith("multipart/form-data; boundary=rs")
    assert b'filename="reel.mp4"' in req["body"] and b"Content-Type: video/mp4" in req["body"]
    assert b"fake video" in req["body"]


def test_schedule_reel_to_two_platforms(video):
    rec = Recorder(recorded("upload.json"), recorded("posts.json"))
    posts = schedule_reel(Client(CFG, rec), video, ["tiktok", "youtube"], "Caption #a", "My title", WHEN,
                          first_comment="Link in bio", clock=FIXED_NOW)
    assert posts == [{"id": "post-tt-1", "integration": "int-tt-1", "platform": "tiktok"},
                     {"id": "post-yt-1", "integration": "int-yt-1", "platform": "youtube"}]
    payload = json.loads(rec.requests[1]["body"])
    assert (payload["type"], payload["date"], payload["shortLink"]) == ("schedule", to_utc_iso(WHEN), False)
    tt, yt = payload["posts"]
    assert tt["integration"] == {"id": "int-tt-1"}
    assert tt["value"] == [{"content": "Caption #a", "image": [{"id": "up-123", "path": "https://uploads.postiz.com/2026/12/06/reel.mp4"}]},
                           {"content": "Link in bio", "image": []}]
    assert tt["settings"]["__type"] == "tiktok" and tt["settings"]["content_posting_method"] == "UPLOAD"
    assert tt["settings"]["privacy_level"] == "PUBLIC_TO_EVERYONE"
    assert yt["settings"] == {"__type": "youtube", "title": "My title", "type": "public",
                              "selfDeclaredMadeForKids": "no", "tags": []}


def test_provider_settings_for_instagram_and_facebook():
    assert postiz.provider_settings("instagram", CFG, "t") == {"__type": "instagram", "post_type": "post", "collaborators": []}
    assert postiz.provider_settings("facebook", CFG, "t") == {"__type": "facebook"}
    assert len(postiz.provider_settings("tiktok", CFG, "x" * 200)["title"]) == 90


def test_post_now_skips_the_time_check(video):
    rec = Recorder(recorded("upload.json"), recorded("posts.json"))
    schedule_reel(Client(CFG, rec), video, ["tiktok"], "c", "t", "2000-01-01T00:00", now=True, clock=FIXED_NOW)
    payload = json.loads(rec.requests[1]["body"])
    assert payload["type"] == "now" and payload["date"] == to_utc_iso("2026-12-06T12:00")


@pytest.mark.parametrize("cfg,platforms,when,match", [
    (PostizSettings(), ["tiktok"], WHEN, "No Postiz API key"),
    (CFG, ["instagram"], WHEN, "Pick your instagram channel"),
    (CFG, [], WHEN, "Pick at least one platform"),
    (CFG, ["tiktok"], "2020-01-01T09:00", "in the past"),
])
def test_refusals_before_any_request(video, cfg, platforms, when, match):
    rec = Recorder()
    with pytest.raises(PostizError, match=match):
        schedule_reel(Client(cfg, rec), video, platforms, "c", "t", when, clock=FIXED_NOW)
    assert rec.requests == []


def test_missing_video(tmp_path):
    with pytest.raises(PostizError, match="Render the reel"):
        schedule_reel(Client(CFG, Recorder()), tmp_path / "none.mp4", ["tiktok"], "c", "t", WHEN, clock=FIXED_NOW)


@pytest.mark.parametrize("error,match", [
    (http_error(401), "Postiz 401 API key rejected"),
    (http_error(429), "rate limit"),
    (urllib.error.URLError("no route"), "Can't reach Postiz"),
    (TimeoutError(), "didn't answer within 60 s"),
])
def test_transport_errors(error, match):
    with pytest.raises(PostizError, match=match):
        Client(CFG, Recorder(error)).integrations()


def test_bad_responses(video):
    with pytest.raises(PostizError, match="isn't JSON"):
        Client(CFG, Recorder(b"<html>")).integrations()
    with pytest.raises(PostizError, match="unexpected /integrations"):
        Client(CFG, Recorder(b"{}")).integrations()
    with pytest.raises(PostizError, match="unexpected /upload"):
        Client(CFG, Recorder(b'{"id": "x"}')).upload(video)
    with pytest.raises(PostizError, match="no post id"):
        Client(CFG, Recorder(b"[]")).create({})


def test_delete_treats_404_as_done():
    Client(CFG, Recorder(http_error(404))).delete("post-1")
    with pytest.raises(PostizError, match="500"):
        Client(CFG, Recorder(http_error(500))).delete("post-1")
    rec = Recorder(b"")
    Client(CFG, rec).delete("post-1")
    assert (rec.requests[0]["method"], rec.requests[0]["url"]) == ("DELETE", "https://api.postiz.com/public/v1/posts/post-1")


def test_utc_conversion():
    old = os.environ.get("TZ")
    os.environ["TZ"] = "America/Toronto"
    time.tzset()
    try:
        assert to_utc_iso("2026-12-01T07:30") == "2026-12-01T12:30:00.000Z"
    finally:  # put the zone back by hand: monkeypatch would restore TZ without calling tzset()
        if old is None:
            os.environ.pop("TZ", None)
        else:
            os.environ["TZ"] = old
        time.tzset()


def test_the_real_transport_is_blocked_in_tests():
    with pytest.raises(AssertionError, match="network"):
        Client(CFG).integrations()


def test_build_post_without_a_first_comment():
    post = build_post(CFG, ["tiktok"], WHEN, "c", "t", {"id": "u", "path": "p"})
    assert post["posts"][0]["value"] == [{"content": "c", "image": [{"id": "u", "path": "p"}]}]
```

- [ ] **Step 3: Run them to see them fail**

Run: `uv run pytest tests/test_studio_postiz.py -q`
Expected: FAIL with `ImportError` (no `reelcut.studio.postiz`).

- [ ] **Step 4: Write the client**

Create `reelcut/studio/postiz.py`:

```python
"""Postiz public-API client for video reels (stdlib only). Docs: https://docs.postiz.com/public-api

Flow: upload the MP4 once (POST /upload, multipart), then create one post (POST /posts) with one item
per platform: value[0].image = [the upload] plus that platform's settings. An optional first comment
rides along as value[1]. The transport is injectable, so tests use recorded responses and never
reach the network.
"""

from __future__ import annotations

import datetime as dt
import json
import secrets
import urllib.error
import urllib.request
from collections.abc import Callable
from pathlib import Path
from typing import Any

from .settings import PostizSettings

TIMEOUT_S = 60
UPLOAD_TIMEOUT_S = 600
MAX_UPLOAD = 1 << 30  # 1 GB
PLATFORM_OF = {"tiktok": "tiktok", "instagram": "instagram", "instagram-standalone": "instagram",
               "youtube": "youtube", "facebook": "facebook"}
HINTS = {401: "API key rejected", 403: "not allowed for this key", 413: "upload too large",
         429: "Postiz rate limit hit, try later"}
Transport = Callable[[urllib.request.Request, float], bytes]


class PostizError(ValueError):
    pass


def urlopen_transport(req: urllib.request.Request, timeout: float) -> bytes:
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read()


class Client:
    def __init__(self, cfg: PostizSettings, transport: Transport | None = None) -> None:
        self.cfg = cfg
        self.transport = transport

    def _request(self, method: str, path: str, body: bytes | None = None, ctype: str | None = None,
                 timeout: float = TIMEOUT_S) -> Any:
        if not self.cfg.api_key:
            raise PostizError("No Postiz API key: add it in Schedule → Settings")
        req = urllib.request.Request(self.cfg.base_url + path, data=body, method=method)
        req.add_header("Authorization", self.cfg.api_key)  # the raw key, no "Bearer" (per the Postiz docs)
        req.add_header("Accept", "application/json")
        req.add_header("User-Agent", "ReelStudio/0.1")
        if ctype:
            req.add_header("Content-Type", ctype)
        transport = self.transport or urlopen_transport
        try:
            raw = transport(req, timeout)
        except urllib.error.HTTPError as e:
            detail = e.read().decode(errors="replace")[:400]
            hint = HINTS.get(e.code)
            raise PostizError(f"Postiz {e.code}{' ' + hint if hint else ''}: {detail}") from None
        except urllib.error.URLError as e:
            raise PostizError(f"Can't reach Postiz at {self.cfg.base_url}: {e.reason}") from None
        except TimeoutError:
            raise PostizError(f"Postiz didn't answer within {timeout:g} s") from None
        if not raw:
            return None
        try:
            return json.loads(raw)
        except json.JSONDecodeError:
            raise PostizError(f"Postiz sent something that isn't JSON: {raw[:200]!r}") from None

    def integrations(self) -> list[dict[str, Any]]:
        data = self._request("GET", "/integrations")
        if not isinstance(data, list):
            raise PostizError("unexpected /integrations response")
        return [{"id": str(i.get("id")), "name": i.get("name") or "", "identifier": i.get("identifier") or "",
                 "platform": PLATFORM_OF.get(i.get("identifier") or ""), "picture": i.get("picture"),
                 "disabled": bool(i.get("disabled"))} for i in data if isinstance(i, dict)]

    def upload(self, file: Path) -> dict[str, str]:
        if file.stat().st_size > MAX_UPLOAD:
            raise PostizError(f"{file.name} is over 1 GB; Postiz won't take it")
        boundary = "rs" + secrets.token_hex(12)
        body = b"".join([
            f"--{boundary}\r\n".encode(),
            f'Content-Disposition: form-data; name="file"; filename="{file.name}"\r\n'.encode(),
            b"Content-Type: video/mp4\r\n\r\n",
            file.read_bytes(),
            f"\r\n--{boundary}--\r\n".encode(),
        ])
        data = self._request("POST", "/upload", body, f"multipart/form-data; boundary={boundary}", UPLOAD_TIMEOUT_S)
        if not isinstance(data, dict) or "id" not in data or "path" not in data:
            raise PostizError(f"unexpected /upload response: {str(data)[:200]}")
        return {"id": str(data["id"]), "path": str(data["path"])}

    def create(self, payload: dict[str, Any]) -> list[dict[str, str]]:
        data = self._request("POST", "/posts", json.dumps(payload).encode(), "application/json")
        posts = ([{"id": str(p["postId"]), "integration": str(p.get("integration", ""))}
                  for p in data if isinstance(p, dict) and p.get("postId")] if isinstance(data, list) else [])
        if not posts:
            raise PostizError(f"Postiz accepted the request but returned no post id: {str(data)[:200]}")
        return posts

    def delete(self, post_id: str) -> None:
        try:
            self._request("DELETE", f"/posts/{post_id}")
        except PostizError as e:
            if "404" not in str(e):  # 404 = already gone, which is what we wanted
                raise


def to_utc_iso(local_when: str) -> str:
    """'2026-12-01T07:30' in this machine's timezone → '2026-12-01T12:30:00.000Z'."""
    local = dt.datetime.fromisoformat(local_when).astimezone()
    return local.astimezone(dt.UTC).strftime("%Y-%m-%dT%H:%M:%S.000Z")


def provider_settings(platform: str, cfg: PostizSettings, title: str) -> dict[str, Any]:
    if platform == "tiktok":
        return {"__type": "tiktok", "title": title[:90], "privacy_level": cfg.tiktok_privacy, "duet": False,
                "stitch": False, "comment": True, "autoAddMusic": "no", "brand_content_toggle": False,
                "brand_organic_toggle": False, "content_posting_method": cfg.tiktok_method}
    if platform == "instagram":
        return {"__type": "instagram", "post_type": "post", "collaborators": []}  # a video post becomes a reel
    if platform == "youtube":
        return {"__type": "youtube", "title": title[:100], "type": cfg.youtube_privacy,
                "selfDeclaredMadeForKids": "no", "tags": []}
    if platform == "facebook":
        return {"__type": "facebook"}
    raise PostizError(f"unknown platform {platform!r}")


def build_post(cfg: PostizSettings, platforms: list[str], when: str, caption: str, title: str,
               media: dict[str, str], first_comment: str | None = None, now: bool = False) -> dict[str, Any]:
    value: list[dict[str, Any]] = [{"content": caption, "image": [media]}]
    if first_comment:
        value.append({"content": first_comment, "image": []})
    return {
        "type": "now" if now else "schedule",
        "date": to_utc_iso(when),
        "shortLink": False,
        "tags": [],
        "posts": [{"integration": {"id": cfg.channels[p].id}, "value": value,
                   "settings": provider_settings(p, cfg, title)} for p in platforms],
    }


def schedule_reel(client: Client, video: Path, platforms: list[str], caption: str, title: str, when: str, *,
                  first_comment: str | None = None, now: bool = False,
                  clock: Callable[[], dt.datetime] | None = None) -> list[dict[str, str]]:
    cfg = client.cfg
    if not cfg.api_key:
        raise PostizError("No Postiz API key: add it in Schedule → Settings")
    if not platforms:
        raise PostizError("Pick at least one platform")
    missing = [p for p in platforms if p not in cfg.channels]
    if missing:
        raise PostizError(f"Pick your {', '.join(missing)} channel in Schedule → Settings first")
    if not video.is_file():
        raise PostizError("Render the reel before sending it")
    current = (clock or dt.datetime.now)().replace(second=0, microsecond=0)
    if not now and dt.datetime.fromisoformat(when) <= current:
        raise PostizError("That time is in the past: pick a new time or use Post now")
    media = client.upload(video)
    at = current.isoformat(timespec="minutes") if now else when
    posts = client.create(build_post(cfg, platforms, at, caption, title, media, first_comment, now))
    by_integration = {cfg.channels[p].id: p for p in platforms}
    return [{**p, "platform": by_integration.get(p["integration"], "")} for p in posts]
```

- [ ] **Step 5: Run the tests**

Run: `uv run pytest tests/test_studio_postiz.py -q`
Expected: all PASS.

- [ ] **Step 6: Commit**

```bash
git add reelcut/studio/postiz.py tests/fixtures/postiz tests/test_studio_postiz.py
git commit -m "Reel Studio: Postiz client for video posts to TikTok, Instagram, YouTube and Facebook, tested on recorded responses" -m "Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```

---

### Task 10: Schedule, performance log, and the `log` / `schedule` / `post` commands

**Files:**
- Create: `reelcut/studio/schedule.py`, `reelcut/studio/performance.py`
- Modify: `reelcut/studio/commands.py` (`log`, `schedule`, `post`), `reelcut/studio/api_reels.py` (`reel_status`)
- Test: `tests/test_studio_schedule.py`, `tests/test_studio_performance.py`

**Interfaces:**
- Consumes: `postiz.Client/PostizError/schedule_reel/urlopen_transport`, `settings.load_settings`, `spec.load_spec/caption_text/Platform/PLATFORMS/ReelSpec`, `workspace.*`.
- Produces:
  - `schedule.ScheduleEntry(id, slug, platforms: list[Platform] (≥ 1, de-duplicated), when: "YYYY-MM-DDTHH:MM" local, status: "planned"|"queued"|"posted"|"failed", channel: "postiz"|"manual", note, error, postiz: list[PostizPost(id, integration, platform)], events: list[{"at", "text"}])`.
  - `schedule.new_id() -> "s_<8 hex>"`, `schedule.minutes(datetime) -> str`, `schedule.schedule_path(root)`, `schedule.load_schedule(root) -> list[ScheduleEntry]` (missing file → `[]`, broken → `ValueError`), `schedule.save_schedule(root, entries)` (sorted by time), `schedule.find(entries, id)`, `schedule.replace(entries, entry) -> list`, `schedule.add_event(entry, text, now=None)`, `schedule.next_free_slot(entries, slots, now) -> str`, `schedule.add(root, slug, platforms, when=None, *, channel="postiz", note="", clock=None) -> ScheduleEntry` (saves), `schedule.apply_update(entry, changes, *, clock=None) -> ScheduleEntry` (keys `when, platforms, note, channel, status`; status only `planned`/`posted`), `schedule.send_to_postiz(root, entry, *, now=False, client=None, clock=None) -> ScheduleEntry` (returns an updated copy; Postiz problems give status `failed` + `error`, never an exception; the caller saves), `schedule.cancel_in_postiz(root, entry, *, client=None, clock=None) -> ScheduleEntry` (raises `PostizError`).
  - `performance.LogEntry(slug, platform, views, likes, comments, shares, date, posted_at, hook, title)`, `performance.log_path(root)`, `performance.append(root, entry)`, `performance.load_log(root)` (bad lines skipped), `performance.latest(entries)` (last line per slug+platform), `performance.hook_of(spec) -> str`, `performance.posted_at(root, slug, platform, now) -> str | None`, `performance.make_entry(root, slug, views, *, platform=None, likes=0, comments=0, shares=0, date=None, clock=None) -> LogEntry`, `performance.best_slots(entries, n=3) -> list["HH:00"]` (needs ≥ 3 posts with `posted_at`), `performance.suggest_slots(root) -> (slots, "performance"|"settings")`.
  - `api_reels.reel_status` now returns `posted` / `scheduled` from the schedule before the lint/render states.
  - CLI: `reelcut log <slug> <views> [--platform P] [--likes N] [--comments N] [--shares N] [--date YYYY-MM-DD]`, `reelcut schedule add <slug> [when] [--platform P]... [--manual] [--note T]`, `reelcut schedule list`, `reelcut schedule remove <id>`, `reelcut post <slug> [--platform P]... [--when W]` (no `--when` = post now).

- [ ] **Step 1: Write the failing schedule tests**

Create `tests/test_studio_schedule.py`:

```python
import datetime as dt
import io
import json
import os
import time
import urllib.error
from pathlib import Path

import pytest
from pydantic import ValidationError

from reelcut.cli import main
from reelcut.studio import api_reels, postiz, schedule
from reelcut.studio.schedule import PostizPost, ScheduleEntry, load_schedule, save_schedule
from reelcut.studio.settings import Channel, PostizSettings, Settings, load_settings, save_settings
from reelcut.studio.spec import ReelSpec, save_spec

FIX = Path(__file__).parent / "fixtures/postiz"
NOW = dt.datetime(2026, 12, 6, 12, 0)


def clock():
    return NOW


class Recorder:
    """A fake Postiz transport: recorded bodies in order, every request remembered."""

    def __init__(self, *responses):
        self.responses = list(responses)
        self.requests = []

    def __call__(self, req, timeout):
        self.requests.append({"method": req.get_method(), "url": req.full_url, "body": req.data})
        r = self.responses.pop(0)
        if isinstance(r, Exception):
            raise r
        return r


def recorded(name):
    return (FIX / name).read_bytes()


def make_reel(root, slug="demo", rendered=True):
    folder = root / "reels" / slug
    folder.mkdir(parents=True)
    save_spec(folder, ReelSpec(title="Demo reel", platform="tiktok",
                               texts=[{"text": "Hook line", "at": 0.0, "duration": 2.0}],
                               post={"caption": "Caption", "hashtags": ["#a"]}), revision=False)
    if rendered:
        (folder / "out").mkdir()
        (folder / "out/reel.mp4").write_bytes(b"fake mp4")
        old = time.time() - 60
        os.utime(folder / "spec.json", (old, old))  # the render is newer than the spec
    return folder


@pytest.fixture
def keyed(studio):
    save_settings(studio, Settings(postiz=PostizSettings(
        api_key="key-1234", channels={"tiktok": Channel(id="int-tt-1"), "youtube": Channel(id="int-yt-1")})))
    return studio


def client_for(root, rec):
    return postiz.Client(load_settings(root).postiz, rec)


def test_entry_normalizes_and_validates():
    e = ScheduleEntry(slug="demo", platforms=["tiktok", "tiktok", "youtube"], when="2030-01-02T09:00:30")
    assert (e.when, e.platforms, e.status, e.channel) == ("2030-01-02T09:00", ["tiktok", "youtube"], "planned", "postiz")
    assert e.id.startswith("s_") and len(e.id) == 10
    for bad in ({"platforms": []}, {"when": "tomorrow"}, {"slug": "Bad Name"}, {"platforms": ["myspace"]}):
        with pytest.raises(ValidationError):
            ScheduleEntry(**{"slug": "demo", "platforms": ["tiktok"], "when": "2030-01-02T09:00", **bad})


def test_save_and_load_sorted(studio):
    late = ScheduleEntry(slug="b", platforms=["tiktok"], when="2030-01-03T09:00")
    early = ScheduleEntry(slug="a", platforms=["youtube"], when="2030-01-01T09:00")
    save_schedule(studio, [late, early])
    data = json.loads((studio / "schedule.json").read_text())
    assert data["version"] == 1 and [e["slug"] for e in data["entries"]] == ["a", "b"]
    assert load_schedule(studio) == [early, late]


def test_missing_and_broken_schedule_file(studio):
    assert load_schedule(studio) == []
    (studio / "schedule.json").write_text("{")
    with pytest.raises(ValueError, match="schedule.json is broken"):
        load_schedule(studio)


def test_next_free_slot():
    slots = ["09:00", "12:30", "19:00"]
    taken = [ScheduleEntry(slug="a", platforms=["tiktok"], when="2026-12-06T12:30")]
    assert schedule.next_free_slot(taken, slots, NOW) == "2026-12-06T19:00"
    taken.append(ScheduleEntry(slug="b", platforms=["tiktok"], when="2026-12-06T19:00"))
    assert schedule.next_free_slot(taken, slots, NOW) == "2026-12-07T09:00"


def test_add_saves_and_needs_a_reel(studio):
    make_reel(studio)
    e = schedule.add(studio, "demo", [], "2030-01-02T09:00", clock=clock)
    assert e.platforms == ["tiktok"]  # the reel's own platform
    assert e.events == [{"at": "2026-12-06T12:00", "text": "Planned"}]
    assert load_schedule(studio) == [e]
    with pytest.raises(ValueError, match="no reel named nope"):
        schedule.add(studio, "nope", ["tiktok"], "2030-01-02T09:00")


def test_send_to_postiz_queues_the_post(keyed):
    make_reel(keyed)
    entry = schedule.add(keyed, "demo", ["tiktok", "youtube"], "2030-01-02T09:00", clock=clock)
    rec = Recorder(recorded("upload.json"), recorded("posts.json"))
    sent = schedule.send_to_postiz(keyed, entry, client=client_for(keyed, rec), clock=clock)
    assert sent.status == "queued" and sent.error == ""
    assert sent.postiz == [PostizPost(id="post-tt-1", integration="int-tt-1", platform="tiktok"),
                           PostizPost(id="post-yt-1", integration="int-yt-1", platform="youtube")]
    assert sent.events[-1]["text"] == "Queued in Postiz for tiktok, youtube"
    payload = json.loads(rec.requests[1]["body"])
    assert payload["posts"][0]["value"] == [{"content": "Caption\n\n#a", "image": [
        {"id": "up-123", "path": "https://uploads.postiz.com/2026/12/06/reel.mp4"}]}]
    assert payload["posts"][1]["settings"]["title"] == "Demo reel"
    assert entry.status == "planned"  # the caller's entry is untouched; it saves the copy


def test_send_now_marks_posted(keyed):
    make_reel(keyed)
    entry = schedule.add(keyed, "demo", ["tiktok"], "2030-01-02T09:00", clock=clock)
    rec = Recorder(recorded("upload.json"), b'[{"postId": "p1", "integration": "int-tt-1"}]')
    sent = schedule.send_to_postiz(keyed, entry, now=True, client=client_for(keyed, rec), clock=clock)
    assert (sent.status, sent.when) == ("posted", "2026-12-06T12:00")
    assert json.loads(rec.requests[1]["body"])["type"] == "now"


def test_stale_render_is_refused(keyed):
    folder = make_reel(keyed)
    later = time.time() + 60
    os.utime(folder / "spec.json", (later, later))  # edited after the render
    entry = schedule.add(keyed, "demo", ["tiktok"], "2030-01-02T09:00")
    rec = Recorder()
    sent = schedule.send_to_postiz(keyed, entry, client=client_for(keyed, rec), clock=clock)
    assert sent.status == "failed" and "render again" in sent.error and rec.requests == []


def test_postiz_errors_mark_the_entry_failed(keyed):
    make_reel(keyed)
    entry = schedule.add(keyed, "demo", ["tiktok"], "2030-01-02T09:00")
    error = urllib.error.HTTPError("https://x", 401, "no", {}, io.BytesIO(b"bad key"))
    sent = schedule.send_to_postiz(keyed, entry, client=client_for(keyed, Recorder(error)), clock=clock)
    assert sent.status == "failed" and "401" in sent.error
    assert sent.events[-1]["text"].startswith("Postiz: Postiz 401")


def test_no_key_fails_without_a_request(studio):
    make_reel(studio)
    entry = schedule.add(studio, "demo", ["tiktok"], "2030-01-02T09:00")
    sent = schedule.send_to_postiz(studio, entry, client=client_for(studio, Recorder()), clock=clock)
    assert sent.status == "failed" and "No Postiz API key" in sent.error


def test_sending_twice_is_refused(keyed):
    make_reel(keyed)
    queued = ScheduleEntry(slug="demo", platforms=["tiktok"], when="2030-01-02T09:00", status="queued",
                           postiz=[PostizPost(id="p1")])
    with pytest.raises(ValueError, match="already queued"):
        schedule.send_to_postiz(keyed, queued, client=client_for(keyed, Recorder()))


def test_cancel_in_postiz(keyed):
    queued = ScheduleEntry(slug="demo", platforms=["tiktok", "youtube"], when="2030-01-02T09:00", status="queued",
                           postiz=[PostizPost(id="p1"), PostizPost(id="p2")])
    rec = Recorder(b"", b"")
    out = schedule.cancel_in_postiz(keyed, queued, client=client_for(keyed, rec), clock=clock)
    assert (out.status, out.postiz) == ("planned", [])
    assert [(r["method"], r["url"].rsplit("/", 1)[1]) for r in rec.requests] == [("DELETE", "p1"), ("DELETE", "p2")]


def test_apply_update_rules():
    e = ScheduleEntry(slug="demo", platforms=["tiktok"], when="2030-01-02T09:00")
    moved = schedule.apply_update(e, {"when": "2030-01-03T19:00", "note": "later"}, clock=clock)
    assert (moved.when, moved.note, moved.events[-1]["text"]) == ("2030-01-03T19:00", "later", "Changed")
    posted = schedule.apply_update(e, {"status": "posted"}, clock=clock)
    assert (posted.status, posted.when, posted.events[-1]["text"]) == ("posted", "2026-12-06T12:00", "Marked as posted")
    with pytest.raises(ValueError, match="can't change"):
        schedule.apply_update(e, {"slug": "other"})
    with pytest.raises(ValueError, match="planned or posted"):
        schedule.apply_update(e, {"status": "queued"})
    queued = ScheduleEntry(slug="demo", platforms=["tiktok"], when="2030-01-02T09:00", status="queued",
                           postiz=[PostizPost(id="p1")])
    with pytest.raises(ValueError, match="cancel it there first"):
        schedule.apply_update(queued, {"when": "2030-01-05T09:00"})
    assert schedule.apply_update(queued, {"note": "ok"}).note == "ok"


def test_reel_status_follows_the_schedule(studio):
    make_reel(studio)
    assert api_reels.reel_status(studio, "demo", [], True) == "rendered"
    entry = schedule.add(studio, "demo", ["tiktok"], "2030-01-02T09:00")
    assert api_reels.reel_status(studio, "demo", [], True) == "scheduled"
    save_schedule(studio, [schedule.apply_update(entry, {"status": "posted"})])
    assert api_reels.reel_status(studio, "demo", [], True) == "posted"
    (studio / "schedule.json").write_text("{")  # a broken schedule doesn't break the reel list
    assert api_reels.reel_status(studio, "demo", [], False) == "linted"


def test_schedule_commands(studio, capsys):
    make_reel(studio)
    assert main(["schedule", "add", "demo", "2030-01-02T09:00", "--platform", "tiktok", "--platform", "youtube"]) == 0
    assert main(["schedule", "add", "demo", "--manual", "--note", "by hand"]) == 0  # next free posting time
    entries = load_schedule(studio)
    assert [e.platforms for e in entries][0] in (["tiktok"], ["tiktok", "youtube"])
    assert {e.channel for e in entries} == {"postiz", "manual"}
    capsys.readouterr()
    assert main(["schedule", "list"]) == 0
    out = capsys.readouterr().out
    assert "2030-01-02T09:00" in out and "(manual)" in out
    assert main(["schedule", "remove", entries[0].id]) == 0
    assert len(load_schedule(studio)) == 1
    assert main(["schedule", "remove", "s_nothere"]) == 1
    assert main(["schedule"]) == 1  # a subcommand is required


def test_schedule_remove_cancels_a_queued_post(keyed, monkeypatch):
    save_schedule(keyed, [ScheduleEntry(id="s_00000001", slug="demo", platforms=["tiktok"], when="2030-01-02T09:00",
                                        status="queued", postiz=[PostizPost(id="p1")])])
    rec = Recorder(b"")
    monkeypatch.setattr(postiz, "urlopen_transport", rec)
    assert main(["schedule", "remove", "s_00000001"]) == 0
    assert rec.requests[0]["method"] == "DELETE" and load_schedule(keyed) == []


def test_post_command(keyed, monkeypatch, capsys):
    make_reel(keyed)
    rec = Recorder(recorded("upload.json"), b'[{"postId": "p1", "integration": "int-tt-1"}]')
    monkeypatch.setattr(postiz, "urlopen_transport", rec)
    assert main(["post", "demo"]) == 0
    assert "Posted demo on tiktok" in capsys.readouterr().out
    assert [e.status for e in load_schedule(keyed)] == ["posted"]
    assert main(["post", "demo", "--when", "2020-01-01T09:00"]) == 1
    assert "in the past" in capsys.readouterr().err
    assert sorted(e.status for e in load_schedule(keyed)) == ["failed", "posted"]  # the failure is kept, with its reason
```

- [ ] **Step 2: Write the failing performance tests**

Create `tests/test_studio_performance.py`:

```python
import datetime as dt

import pytest

from reelcut.cli import main
from reelcut.studio import performance
from reelcut.studio.performance import LogEntry, append, best_slots, hook_of, latest, load_log, make_entry
from reelcut.studio.schedule import ScheduleEntry, save_schedule
from reelcut.studio.spec import ReelSpec, save_spec

NOW = dt.datetime(2026, 12, 6, 12, 0)


def make_reel(root, slug="demo"):
    folder = root / "reels" / slug
    folder.mkdir(parents=True)
    save_spec(folder, ReelSpec(title="Demo reel", platform="tiktok",
                               texts=[{"text": "Late text", "at": 5.0}, {"text": "Hook\nline", "at": 0.5}],
                               post={"caption": "Caption"}), revision=False)


def entry(slug="demo", platform="tiktok", views=100, posted_at=None, hook=""):
    return LogEntry(slug=slug, platform=platform, views=views, date="2026-12-06", posted_at=posted_at, hook=hook)


def test_log_and_latest(studio):
    append(studio, entry(views=100))
    append(studio, entry(platform="youtube", views=40))
    append(studio, entry(views=250))  # newer numbers for the same post
    rows = latest(load_log(studio))
    assert sorted((r.platform, r.views) for r in rows) == [("tiktok", 250), ("youtube", 40)]


def test_bad_lines_are_skipped(studio):
    path = performance.log_path(studio)
    path.write_text('not json\n{"slug": "demo"}\n\n' + entry().model_dump_json() + "\n")
    assert [e.views for e in load_log(studio)] == [100]


def test_log_entry_checks():
    with pytest.raises(ValueError):
        entry(views=-1)
    with pytest.raises(ValueError):
        LogEntry(slug="demo", platform="tiktok", views=1, date="yesterday")


def test_hook_of():
    assert hook_of(ReelSpec(title="t", texts=[{"text": "Late", "at": 5.0}, {"text": "Big\n hook", "at": 0.5}])) == "Big hook"
    assert hook_of(ReelSpec(title="t", texts=[{"text": "Late", "at": 5.0}], post={"caption": "First line\nmore"})) == "First line"
    assert hook_of(ReelSpec(title="t")) == ""


def test_make_entry_reads_the_reel_and_the_schedule(studio):
    make_reel(studio)
    save_schedule(studio, [
        ScheduleEntry(slug="demo", platforms=["tiktok"], when="2026-12-01T19:00", status="posted"),
        ScheduleEntry(slug="demo", platforms=["tiktok"], when="2030-01-01T09:00", status="queued"),  # future
        ScheduleEntry(slug="demo", platforms=["youtube"], when="2026-12-02T09:00", status="posted"),
    ])
    e = make_entry(studio, "demo", 500, likes=20, clock=lambda: NOW)
    assert (e.platform, e.views, e.likes, e.date) == ("tiktok", 500, 20, "2026-12-06")
    assert (e.posted_at, e.hook, e.title) == ("2026-12-01T19:00", "Hook line", "Demo reel")
    assert make_entry(studio, "demo", 5, platform="facebook", clock=lambda: NOW).posted_at is None
    with pytest.raises(ValueError, match="no reel named nope"):
        make_entry(studio, "nope", 1)


def test_best_slots():
    rows = [entry(slug="a", views=1000, posted_at="2026-12-01T19:00"), entry(slug="b", views=800, posted_at="2026-12-02T19:30"),
            entry(slug="c", views=100, posted_at="2026-12-03T09:00"), entry(slug="d", views=300, posted_at="2026-12-04T12:30")]
    assert best_slots(rows) == ["19:00", "12:00", "09:00"]
    assert best_slots(rows, n=1) == ["19:00"]
    assert best_slots(rows[:2] + [entry(slug="e")]) == []  # only two posts have a posting time


def test_suggest_slots_falls_back_to_settings(studio):
    assert performance.suggest_slots(studio) == (["09:00", "12:30", "19:00"], "settings")
    for i, hour in enumerate((9, 12, 19)):
        append(studio, entry(slug=f"r{i}", views=100 * (i + 1), posted_at=f"2026-12-0{i + 1}T{hour:02d}:00"))
    assert performance.suggest_slots(studio) == (["19:00", "12:00", "09:00"], "performance")


def test_log_command(studio, capsys):
    make_reel(studio)
    assert main(["log", "demo", "1200", "--likes", "30", "--date", "2026-12-05"]) == 0
    assert "Logged 1200 views for demo on tiktok" in capsys.readouterr().out
    (e,) = load_log(studio)
    assert (e.platform, e.views, e.likes, e.date) == ("tiktok", 1200, 30, "2026-12-05")
    assert main(["log", "demo", "lots"]) == 1
    assert main(["log", "nope", "5"]) == 1
```

- [ ] **Step 3: Run them to see them fail**

Run: `uv run pytest tests/test_studio_schedule.py tests/test_studio_performance.py -q`
Expected: FAIL with `ImportError` (no `reelcut.studio.schedule`).

- [ ] **Step 4: Write the schedule module**

Create `reelcut/studio/schedule.py`:

```python
"""schedule.json: planned posts. One entry is one reel at one time, on one or more platforms.

Statuses: planned (not sent anywhere), queued (Postiz has it for later), posted, failed (the last
send went wrong; `error` says why, and it can be sent again). Times are local, minute precision.
"""

from __future__ import annotations

import datetime as dt
import json
import secrets
from collections.abc import Callable
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from . import postiz
from .settings import load_settings
from .spec import Platform, caption_text, load_spec
from .workspace import atomic_write, check_slug, reel_dir

Status = Literal["planned", "queued", "posted", "failed"]
Clock = Callable[[], dt.datetime]
EDITABLE = ("when", "platforms", "note", "channel", "status")
SEARCH_DAYS = 15


def new_id() -> str:
    return "s_" + secrets.token_hex(4)


def minutes(when: dt.datetime) -> str:
    return when.replace(second=0, microsecond=0).isoformat(timespec="minutes")


class PostizPost(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str
    integration: str = ""
    platform: str = ""


class ScheduleEntry(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str = Field(default_factory=new_id)
    slug: str
    platforms: list[Platform] = Field(min_length=1)
    when: str
    status: Status = "planned"
    channel: Literal["postiz", "manual"] = "postiz"
    note: str = ""
    error: str = ""
    postiz: list[PostizPost] = Field(default_factory=list)
    events: list[dict[str, str]] = Field(default_factory=list)

    @field_validator("slug")
    @classmethod
    def _slug(cls, v: str) -> str:
        return check_slug(v)

    @field_validator("platforms")
    @classmethod
    def _platforms(cls, v: list[str]) -> list[str]:
        return list(dict.fromkeys(v))

    @field_validator("when")
    @classmethod
    def _when(cls, v: str) -> str:
        try:
            when = dt.datetime.fromisoformat(v.strip())
        except ValueError:
            raise ValueError(f"{v!r} is not a date and time like 2026-12-08T19:00") from None
        if when.tzinfo is not None:
            when = when.astimezone().replace(tzinfo=None)
        return minutes(when)


def schedule_path(root: Path) -> Path:
    return root / "schedule.json"


def load_schedule(root: Path) -> list[ScheduleEntry]:
    path = schedule_path(root)
    if not path.exists():
        return []
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return [ScheduleEntry.model_validate(e) for e in data["entries"]]
    except (ValueError, KeyError, TypeError) as e:
        raise ValueError(f"schedule.json is broken ({e}); fix or delete it") from None


def save_schedule(root: Path, entries: list[ScheduleEntry]) -> None:
    ordered = sorted(entries, key=lambda e: (e.when, e.id))
    data = {"version": 1, "entries": [e.model_dump(mode="json") for e in ordered]}
    atomic_write(schedule_path(root), json.dumps(data, indent=2, ensure_ascii=False) + "\n")


def find(entries: list[ScheduleEntry], entry_id: str) -> ScheduleEntry:
    for e in entries:
        if e.id == entry_id:
            return e
    raise ValueError(f"there is no scheduled post {entry_id!r}")


def replace(entries: list[ScheduleEntry], entry: ScheduleEntry) -> list[ScheduleEntry]:
    return [entry if e.id == entry.id else e for e in entries]


def add_event(entry: ScheduleEntry, text: str, now: dt.datetime | None = None) -> None:
    entry.events.append({"at": minutes(now or dt.datetime.now()), "text": text})


def next_free_slot(entries: list[ScheduleEntry], slots: list[str], now: dt.datetime) -> str:
    """The first posting time (from `slots`, HH:MM) after `now` that no entry uses yet."""
    taken = {e.when for e in entries}
    for day in range(SEARCH_DAYS):
        date = (now + dt.timedelta(days=day)).date()
        for slot in sorted(slots):
            hour, minute = (int(x) for x in slot.split(":"))
            at = dt.datetime.combine(date, dt.time(hour, minute))
            if at > now and minutes(at) not in taken:
                return minutes(at)
    return minutes(now + dt.timedelta(days=SEARCH_DAYS))


def _reel_spec_path(root: Path, slug: str) -> Path:
    path = reel_dir(root, check_slug(slug)) / "spec.json"
    if not path.is_file():
        raise ValueError(f"there is no reel named {slug}")
    return path


def add(root: Path, slug: str, platforms: list[str], when: str | None = None, *, channel: str = "postiz",
        note: str = "", clock: Clock | None = None) -> ScheduleEntry:
    spec_path = _reel_spec_path(root, slug)
    now = (clock or dt.datetime.now)()
    entries = load_schedule(root)
    entry = ScheduleEntry(slug=slug, platforms=list(platforms) or [load_spec(spec_path).platform],
                          when=when or next_free_slot(entries, load_settings(root).slots, now),
                          channel=channel, note=note)
    add_event(entry, "Planned", now)
    save_schedule(root, [*entries, entry])
    return entry


def _in_postiz(entry: ScheduleEntry) -> bool:
    return entry.status == "queued" and bool(entry.postiz)


def apply_update(entry: ScheduleEntry, changes: dict[str, Any], *, clock: Clock | None = None) -> ScheduleEntry:
    unknown = set(changes) - set(EDITABLE)
    if unknown:
        raise ValueError(f"can't change {', '.join(sorted(unknown))} here")
    status = changes.get("status")
    if status not in (None, "planned", "posted"):
        raise ValueError("a post can only be marked planned or posted by hand")
    moving = {"when", "platforms", "channel"} & set(changes)
    if _in_postiz(entry) and (moving or status == "planned"):
        raise ValueError("This post is queued in Postiz: cancel it there first, then change it")
    now = (clock or dt.datetime.now)()
    data = entry.model_dump()
    data.update({k: v for k, v in changes.items() if k != "status"})
    new = ScheduleEntry.model_validate(data)
    if status == "posted" and entry.status != "posted":
        new.status, new.error = "posted", ""
        if dt.datetime.fromisoformat(new.when) > now:
            new.when = minutes(now)
        add_event(new, "Marked as posted", now)
    elif status == "planned" and entry.status != "planned":
        new.status, new.error = "planned", ""
        add_event(new, "Back to planned", now)
    elif moving or "note" in changes:
        add_event(new, "Changed", now)
    return new


def send_to_postiz(root: Path, entry: ScheduleEntry, *, now: bool = False, client: postiz.Client | None = None,
                   clock: Clock | None = None) -> ScheduleEntry:
    """Uploads the render and schedules it (or posts it now) through Postiz.

    Returns an updated copy for the caller to save. Postiz problems don't raise: the copy has
    status "failed" and the reason in `error`. Refusals that need no network (already sent, no
    such reel) raise ValueError.
    """
    if _in_postiz(entry):
        raise ValueError("This post is already queued in Postiz")
    if entry.status == "posted":
        raise ValueError("This post is already posted")
    spec_path = _reel_spec_path(root, entry.slug)
    video = spec_path.parent / "out/reel.mp4"
    spec = load_spec(spec_path)
    current = (clock or dt.datetime.now)().replace(second=0, microsecond=0)
    out = entry.model_copy(deep=True)
    try:
        if video.is_file() and video.stat().st_mtime < spec_path.stat().st_mtime:
            raise postiz.PostizError("The reel changed after its last render: render again before sending")
        client = client or postiz.Client(load_settings(root).postiz)
        posts = postiz.schedule_reel(client, video, list(entry.platforms), caption_text(spec), spec.title, entry.when,
                                     first_comment=spec.post.first_comment, now=now, clock=lambda: current)
    except postiz.PostizError as e:
        out.status, out.error = "failed", str(e)
        add_event(out, f"Postiz: {e}", current)
        return out
    out.postiz = [PostizPost(**p) for p in posts]
    out.channel, out.error = "postiz", ""
    if now:
        out.status, out.when = "posted", minutes(current)
        add_event(out, "Posted now through Postiz", current)
    else:
        out.status = "queued"
        add_event(out, f"Queued in Postiz for {', '.join(entry.platforms)}", current)
    return out


def cancel_in_postiz(root: Path, entry: ScheduleEntry, *, client: postiz.Client | None = None,
                     clock: Clock | None = None) -> ScheduleEntry:
    """Deletes the entry's queued Postiz posts; returns a planned copy. Raises PostizError."""
    if not entry.postiz:
        return entry
    if entry.status == "posted":
        raise ValueError("Already posted: delete it on the platform itself")
    client = client or postiz.Client(load_settings(root).postiz)
    for post in entry.postiz:
        client.delete(post.id)
    out = entry.model_copy(deep=True)
    out.postiz, out.status = [], "planned"
    add_event(out, "Cancelled in Postiz", (clock or dt.datetime.now)())
    return out
```

- [ ] **Step 5: Write the performance module**

Create `reelcut/studio/performance.py`:

```python
"""performance/log.jsonl: the numbers each posted reel got. They feed Results and the context pack.

Logging the same reel and platform again records newer numbers; analytics read the last line per
(slug, platform). `posted_at` comes from the schedule, so best posting times can be learned.
"""

from __future__ import annotations

import datetime as dt
from collections import defaultdict
from collections.abc import Callable
from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator

from .schedule import load_schedule
from .settings import load_settings
from .spec import Platform, ReelSpec, load_spec
from .workspace import check_slug, reel_dir

HOOK_SECONDS = 3.0  # a text that starts this early counts as the hook
MIN_TIMED_POSTS = 3


class LogEntry(BaseModel):
    model_config = ConfigDict(extra="ignore")

    slug: str
    platform: Platform
    views: int = Field(ge=0)
    likes: int = Field(0, ge=0)
    comments: int = Field(0, ge=0)
    shares: int = Field(0, ge=0)
    date: str
    posted_at: str | None = None
    hook: str = ""
    title: str = ""

    @field_validator("date")
    @classmethod
    def _date(cls, v: str) -> str:
        return dt.date.fromisoformat(v).isoformat()


def log_path(root: Path) -> Path:
    return root / "performance" / "log.jsonl"


def append(root: Path, entry: LogEntry) -> None:
    path = log_path(root)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as f:
        f.write(entry.model_dump_json() + "\n")


def load_log(root: Path) -> list[LogEntry]:
    path = log_path(root)
    if not path.is_file():
        return []
    out = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        try:
            out.append(LogEntry.model_validate_json(line))
        except ValidationError:  # bad JSON or missing fields: skip the line, keep the rest
            continue
    return out


def latest(entries: list[LogEntry]) -> list[LogEntry]:
    last: dict[tuple[str, str], LogEntry] = {}
    for e in entries:
        last[(e.slug, e.platform)] = e
    return list(last.values())


def hook_of(spec: ReelSpec) -> str:
    early = [t for t in sorted(spec.texts, key=lambda t: t.at) if t.at <= HOOK_SECONDS]
    if early:
        return " ".join(early[0].text.split())
    return spec.post.caption.strip().split("\n")[0].strip()


def posted_at(root: Path, slug: str, platform: str, now: dt.datetime) -> str | None:
    """When the schedule says this reel went out on this platform (the latest such time up to now)."""
    times = [e.when for e in load_schedule(root)
             if e.slug == slug and platform in e.platforms and e.status in ("queued", "posted")
             and dt.datetime.fromisoformat(e.when) <= now]
    return max(times) if times else None


def make_entry(root: Path, slug: str, views: int, *, platform: str | None = None, likes: int = 0, comments: int = 0,
               shares: int = 0, date: str | None = None, clock: Callable[[], dt.datetime] | None = None) -> LogEntry:
    spec_path = reel_dir(root, check_slug(slug)) / "spec.json"
    if not spec_path.is_file():
        raise ValueError(f"there is no reel named {slug}")
    spec = load_spec(spec_path)
    now = (clock or dt.datetime.now)()
    chosen = platform or spec.platform
    return LogEntry(slug=slug, platform=chosen, views=views, likes=likes, comments=comments, shares=shares,
                    date=date or now.date().isoformat(), posted_at=posted_at(root, slug, chosen, now),
                    hook=hook_of(spec), title=spec.title)


def best_slots(entries: list[LogEntry], n: int = 3) -> list[str]:
    """Posting hours ranked by average views ("19:00", ...); empty until 3 posts have a posting time."""
    timed = [e for e in entries if e.posted_at]
    if len(timed) < MIN_TIMED_POSTS:
        return []
    by_hour: dict[int, list[int]] = defaultdict(list)
    for e in timed:
        by_hour[dt.datetime.fromisoformat(e.posted_at).hour].append(e.views)
    ranked = sorted(by_hour.items(), key=lambda kv: (-sum(kv[1]) / len(kv[1]), kv[0]))
    return [f"{hour:02d}:00" for hour, _ in ranked[:n]]


def suggest_slots(root: Path) -> tuple[list[str], str]:
    best = best_slots(latest(load_log(root)))
    return (best, "performance") if best else (load_settings(root).slots, "settings")
```

- [ ] **Step 6: Make the reel status follow the schedule**

In `reelcut/studio/api_reels.py`, add the import:

```python
from .schedule import load_schedule
```

and replace `reel_status` with:

```python
def reel_status(root: Path, slug: str, issues: list[Issue], fresh: bool) -> str:
    try:
        planned = [e for e in load_schedule(root) if e.slug == slug]
    except ValueError:  # a broken schedule.json shows on the Schedule page, not here
        planned = []
    if any(e.status == "posted" for e in planned):
        return "posted"
    if any(e.status in ("planned", "queued") for e in planned):
        return "scheduled"
    if has_errors(issues):
        return "draft"
    return "rendered" if fresh else "linted"
```

- [ ] **Step 7: Add the commands**

In `reelcut/studio/commands.py` add the imports:

```python
import datetime as dt

from . import schedule
from .performance import append, make_entry
from .spec import PLATFORMS
```

Add to the end of `add_parsers`:

```python
    p = sub.add_parser("log", help="record a posted reel's numbers in performance/log.jsonl")
    p.add_argument("slug")
    p.add_argument("views", type=int)
    p.add_argument("--platform", choices=PLATFORMS, help="default: the reel's platform")
    p.add_argument("--likes", type=int, default=0)
    p.add_argument("--comments", type=int, default=0)
    p.add_argument("--shares", type=int, default=0)
    p.add_argument("--date", help="YYYY-MM-DD the numbers were read (default: today)")

    p = sub.add_parser("schedule", help="plan posts in schedule.json")
    ssub = p.add_subparsers(dest="schedule_command", required=True, parser_class=type(p))
    q = ssub.add_parser("add", help="plan a reel for a time")
    q.add_argument("slug")
    q.add_argument("when", nargs="?", help="YYYY-MM-DDTHH:MM, local time (default: the next free posting time)")
    q.add_argument("--platform", action="append", choices=PLATFORMS, dest="platforms",
                   help="repeat for several (default: the reel's platform)")
    q.add_argument("--manual", action="store_true", help="you post it yourself, not through Postiz")
    q.add_argument("--note", default="")
    ssub.add_parser("list", help="show planned posts")
    q = ssub.add_parser("remove", help="remove a planned post (cancels it in Postiz when queued there)")
    q.add_argument("id")

    p = sub.add_parser("post", help="send a rendered reel through Postiz now, or for later with --when")
    p.add_argument("slug")
    p.add_argument("--platform", action="append", choices=PLATFORMS, dest="platforms",
                   help="repeat for several (default: the reel's platform)")
    p.add_argument("--when", help="YYYY-MM-DDTHH:MM, local time (default: post now)")
```

`type(p)` is cli.py's `_Parser`, so a missing subcommand is a `reelcut:` error with exit 1 like every other usage mistake.

Add the handlers above `COMMANDS`, and register them (`"log": cmd_log, "schedule": cmd_schedule, "post": cmd_post`):

```python
def cmd_log(args: argparse.Namespace) -> int:
    root = workspace.ensure()
    entry = make_entry(root, args.slug, args.views, platform=args.platform, likes=args.likes,
                       comments=args.comments, shares=args.shares, date=args.date)
    append(root, entry)
    print(f"Logged {entry.views} views for {entry.slug} on {entry.platform}")
    return 0


def _entry_line(e: schedule.ScheduleEntry) -> str:
    manual = "  (manual)" if e.channel == "manual" else ""
    return f"{e.id}  {e.when}  {e.status:<8}  {e.slug}  {', '.join(e.platforms)}{manual}"


def cmd_schedule(args: argparse.Namespace) -> int:
    root = workspace.ensure()
    if args.schedule_command == "add":
        entry = schedule.add(root, args.slug, args.platforms or [], args.when,
                             channel="manual" if args.manual else "postiz", note=args.note)
        print(_entry_line(entry))
        return 0
    entries = schedule.load_schedule(root)
    if args.schedule_command == "list":
        for e in entries:
            print(_entry_line(e))
        if not entries:
            print("Nothing planned.")
        return 0
    entry = schedule.find(entries, args.id)
    if entry.postiz and entry.status == "queued":
        schedule.cancel_in_postiz(root, entry)
    schedule.save_schedule(root, [e for e in entries if e.id != entry.id])
    print(f"Removed {entry.id}")
    return 0


def cmd_post(args: argparse.Namespace) -> int:
    root = workspace.ensure()
    when = args.when or schedule.minutes(dt.datetime.now())
    entry = schedule.add(root, args.slug, args.platforms or [], when)
    sent = schedule.send_to_postiz(root, entry, now=args.when is None)
    schedule.save_schedule(root, schedule.replace(schedule.load_schedule(root), sent))
    if sent.status == "failed":
        print(f"reelcut: {sent.error}", file=sys.stderr)
        return 1
    verb = "Posted" if sent.status == "posted" else f"Queued for {sent.when}:"
    print(f"{verb} {sent.slug} on {', '.join(sent.platforms)} ({sent.id})")
    return 0
```

- [ ] **Step 8: Run the tests**

Run: `uv run pytest tests/test_studio_schedule.py tests/test_studio_performance.py tests/test_studio_reels.py -q`
Expected: all PASS.
Run: `uv run pytest -m "not slow" -q`
Expected: all PASS.

- [ ] **Step 9: Commit**

```bash
git add reelcut/studio/schedule.py reelcut/studio/performance.py reelcut/studio/commands.py reelcut/studio/api_reels.py tests/test_studio_schedule.py tests/test_studio_performance.py
git commit -m "Reel Studio: schedule.json, the performance log, and the log, schedule and post commands" -m "Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```

---

### Task 11: Schedule page (week, Postiz, manual posting, settings)

**Files:**
- Create: `reelcut/studio/api_schedule.py`, `reelcut/studio/ui/schedule.js`
- Modify: `reelcut/studio/app.py` (`PAGE_MODULES`), `reelcut/studio/ui/index.html` (script tag)
- Test: `tests/test_studio_schedule_api.py`

**Interfaces:**
- Consumes: `schedule.*`, `performance.suggest_slots`, `postiz.Client/PostizError`, `settings.*`, `api_reels.file_url`, `agents.open_path`, `spec.load_spec/caption_text/PLATFORMS`, `workspace.reel_dir/slugs`.
- Produces:
  - `api_schedule.settings_view(settings) -> dict` (the API key only as `key_hint`, `••••` + last 4).
  - Routes: `GET /api/schedule?start=YYYY-MM-DD` → `{start, days: [{date, label, today, entries: [entry + title, poster]}] (7), slots, slots_source, next_slot, reels: [{slug, title, platform, poster, rendered}], platforms, default_platforms, postiz_ready, channels}`; `POST /api/schedule/add {slug, platforms, when?, channel?, note?}` → `{entry}`; `POST /api/schedule/update {id, ...changes}` → `{entry}`; `POST /api/schedule/delete {id}` (cancels a queued Postiz post first); `POST /api/schedule/postiz {id, now}` → `{job}`; `POST /api/schedule/manual {id}` → opens `reels/<slug>/out/`, returns `{caption, first_comment}`; `GET /api/settings`; `POST /api/settings {postiz: {base_url?, api_key? (blank keeps the old key), clear_key?, channels?, tiktok_method?, tiktok_privacy?, youtube_privacy?}, default_platforms?, slots?}`; `POST /api/postiz/channels` → `{channels: [{id, name, platform, picture, disabled}]}` (only the four platforms).
  - `PAGE_MODULES = ("api_reels", "api_media", "api_schedule")`.

- [ ] **Step 1: Write the failing tests**

Create `tests/test_studio_schedule_api.py`:

```python
import json
import os
import stat
import time
from pathlib import Path

import pytest

from reelcut.studio import agents, postiz
from reelcut.studio.schedule import PostizPost, ScheduleEntry, load_schedule, save_schedule
from reelcut.studio.settings import Channel, PostizSettings, Settings, load_settings, save_settings
from reelcut.studio.spec import ReelSpec, save_spec

FIX = Path(__file__).parent / "fixtures/postiz"


class Recorder:
    def __init__(self, *responses):
        self.responses = list(responses)
        self.requests = []

    def __call__(self, req, timeout):
        self.requests.append({"method": req.get_method(), "url": req.full_url, "body": req.data})
        return self.responses.pop(0)


def make_reel(root, slug="demo"):
    folder = root / "reels" / slug
    folder.mkdir(parents=True)
    save_spec(folder, ReelSpec(title="Demo reel", platform="tiktok",
                               post={"caption": "Caption", "hashtags": ["#a"], "first_comment": "Link in bio"}),
              revision=False)
    (folder / "out").mkdir()
    (folder / "out/reel.mp4").write_bytes(b"fake mp4")
    old = time.time() - 60
    os.utime(folder / "spec.json", (old, old))
    return folder


@pytest.fixture
def keyed(studio):
    save_settings(studio, Settings(postiz=PostizSettings(api_key="key-1234", channels={"tiktok": Channel(id="int-tt-1")})))
    return studio


def test_week_view_and_adding(client, studio):
    make_reel(studio)
    status, data = client.post("/api/schedule/add", {"slug": "demo", "platforms": ["tiktok"], "when": "2030-01-02T09:00"})
    assert status == 200 and data["entry"]["status"] == "planned"
    status, week = client.get("/api/schedule?start=2030-01-01")
    assert status == 200 and len(week["days"]) == 7 and week["start"] == "2030-01-01"
    assert week["days"][0]["entries"] == [] and week["days"][1]["date"] == "2030-01-02"
    (shown,) = week["days"][1]["entries"]
    assert (shown["slug"], shown["title"], shown["when"]) == ("demo", "Demo reel", "2030-01-02T09:00")
    assert week["slots_source"] == "settings" and week["slots"] == ["09:00", "12:30", "19:00"]
    assert week["postiz_ready"] is False and week["channels"] == []
    assert week["reels"] == [{"slug": "demo", "title": "Demo reel", "platform": "tiktok", "poster": None, "rendered": True}]
    assert client.get("/api/schedule?start=soon")[0] == 400


def test_add_refusals(client, studio):
    status, data = client.post("/api/schedule/add", {"slug": "nope", "platforms": ["tiktok"]})
    assert status == 400 and "no reel named nope" in data["errors"][0]
    make_reel(studio)
    assert client.post("/api/schedule/add", {"slug": "demo", "platforms": ["myspace"]})[0] == 400
    assert client.post("/api/schedule/add", {"slug": "demo", "platforms": ["tiktok"], "channel": "fax"})[0] == 400


def test_update_and_mark_posted(client, studio):
    make_reel(studio)
    _, data = client.post("/api/schedule/add", {"slug": "demo", "platforms": ["tiktok"], "when": "2030-01-02T09:00"})
    entry_id = data["entry"]["id"]
    status, data = client.post("/api/schedule/update", {"id": entry_id, "note": "film first", "platforms": ["tiktok", "youtube"]})
    assert status == 200 and data["entry"]["note"] == "film first" and data["entry"]["platforms"] == ["tiktok", "youtube"]
    status, data = client.post("/api/schedule/update", {"id": entry_id, "status": "posted"})
    assert data["entry"]["status"] == "posted"
    assert load_schedule(studio)[0].status == "posted"
    status, data = client.post("/api/schedule/update", {"id": entry_id, "slug": "x"})
    assert status == 400 and "can't change" in data["errors"][0]
    assert client.post("/api/schedule/update", {"id": "s_nothere", "note": "x"})[0] == 400


def test_send_through_postiz_in_a_job(client, keyed, monkeypatch):
    make_reel(keyed)
    rec = Recorder((FIX / "upload.json").read_bytes(), b'[{"postId": "p1", "integration": "int-tt-1"}]')
    monkeypatch.setattr(postiz, "urlopen_transport", rec)
    _, data = client.post("/api/schedule/add", {"slug": "demo", "platforms": ["tiktok"], "when": "2030-01-02T09:00"})
    status, data = client.post("/api/schedule/postiz", {"id": data["entry"]["id"]})
    assert status == 200
    job = client.wait_job(data["job"]["id"])
    assert job["status"] == "done", job
    (entry,) = load_schedule(keyed)
    assert entry.status == "queued" and entry.postiz[0].id == "p1"
    body = json.loads(rec.requests[1]["body"])
    assert body["posts"][0]["value"][1] == {"content": "Link in bio", "image": []}
    status, data = client.post("/api/schedule/postiz", {"id": entry.id})
    assert status == 400 and "already sent" in data["errors"][0]


def test_a_failed_send_is_saved(client, studio):
    make_reel(studio)
    _, data = client.post("/api/schedule/add", {"slug": "demo", "platforms": ["tiktok"], "when": "2030-01-02T09:00"})
    _, data = client.post("/api/schedule/postiz", {"id": data["entry"]["id"]})
    job = client.wait_job(data["job"]["id"])
    assert job["status"] == "failed" and "No Postiz API key" in job["message"]
    (entry,) = load_schedule(studio)
    assert entry.status == "failed" and "No Postiz API key" in entry.error


def test_delete_cancels_a_queued_post(client, keyed, monkeypatch):
    save_schedule(keyed, [ScheduleEntry(id="s_00000001", slug="demo", platforms=["tiktok"], when="2030-01-02T09:00",
                                        status="queued", postiz=[PostizPost(id="p1")])])
    rec = Recorder(b"")
    monkeypatch.setattr(postiz, "urlopen_transport", rec)
    assert client.post("/api/schedule/delete", {"id": "s_00000001"})[0] == 200
    assert rec.requests[0]["method"] == "DELETE" and load_schedule(keyed) == []


def test_manual_posting_opens_the_folder(client, studio, monkeypatch):
    make_reel(studio)
    opened = []
    monkeypatch.setattr(agents, "open_path", opened.append)
    _, data = client.post("/api/schedule/add", {"slug": "demo", "platforms": ["tiktok"], "channel": "manual"})
    status, data = client.post("/api/schedule/manual", {"id": data["entry"]["id"]})
    assert status == 200 and data["caption"] == "Caption\n\n#a" and data["first_comment"] == "Link in bio"
    assert opened == [studio / "reels/demo/out"]


def test_settings_never_send_the_key_back(client, studio):
    status, data = client.post("/api/settings", {"postiz": {"api_key": "secret-9876"}, "slots": ["19:00", "08:00"]})
    assert status == 200 and data["postiz"]["key_hint"] == "••••9876" and data["slots"] == ["08:00", "19:00"]
    assert "secret" not in json.dumps(data) and "secret" not in json.dumps(client.get("/api/settings")[1])
    assert stat.S_IMODE((studio / "settings.json").stat().st_mode) == 0o600
    client.post("/api/settings", {"postiz": {"api_key": "", "tiktok_method": "DIRECT_POST"}})  # blank keeps the key
    s = load_settings(studio)
    assert (s.postiz.api_key, s.postiz.tiktok_method) == ("secret-9876", "DIRECT_POST")
    client.post("/api/settings", {"postiz": {"clear_key": True}})
    assert load_settings(studio).postiz.api_key == ""
    status, data = client.post("/api/settings", {"slots": ["25:00"]})
    assert status == 400 and "HH:MM" in data["errors"][0]
    assert client.post("/api/settings", {"postiz": {"base_url": "http://evil.example"}})[0] == 400


def test_channels_come_from_postiz(client, keyed, monkeypatch):
    monkeypatch.setattr(postiz, "urlopen_transport", Recorder((FIX / "integrations.json").read_bytes()))
    status, data = client.post("/api/postiz/channels", {})
    assert status == 200
    assert [(c["id"], c["platform"]) for c in data["channels"]] == [
        ("int-tt-1", "tiktok"), ("int-ig-1", "instagram"), ("int-yt-1", "youtube"), ("int-fb-1", "facebook")]


def test_channels_without_a_key(client):
    status, data = client.post("/api/postiz/channels", {})
    assert status == 400 and "No Postiz API key" in data["errors"][0]
```

- [ ] **Step 2: Run them to see them fail**

Run: `uv run pytest tests/test_studio_schedule_api.py -q`
Expected: FAIL (the routes answer 404 "unknown endpoint").

- [ ] **Step 3: Write the Schedule API**

Create `reelcut/studio/api_schedule.py`:

```python
"""Schedule page API: the week, planned posts, Postiz sending (in a job), manual posting, settings."""

from __future__ import annotations

import datetime as dt
from pathlib import Path
from typing import Any

from . import agents, postiz, routes, schedule
from .api_reels import file_url
from .performance import suggest_slots
from .routes import App
from .settings import Settings, load_settings, save_settings
from .spec import PLATFORMS, caption_text, load_spec
from .workspace import reel_dir, slugs

POSTIZ_TIMEOUT_S = 900  # a 600 s upload plus the create request
POSTIZ_FIELDS = ("base_url", "channels", "tiktok_method", "tiktok_privacy", "youtube_privacy")


def _reel_info(root: Path, slug: str) -> dict[str, Any]:
    folder = reel_dir(root, slug)
    try:
        spec = load_spec(folder / "spec.json")
        title, platform = spec.title, spec.platform
    except (OSError, ValueError):
        title, platform = slug, ""
    return {"slug": slug, "title": title, "platform": platform, "poster": file_url(root, folder / "out/poster.jpg"),
            "rendered": (folder / "out/reel.mp4").is_file()}


def _entry_view(entry: schedule.ScheduleEntry, reels: dict[str, dict[str, Any]]) -> dict[str, Any]:
    info = reels.get(entry.slug, {"title": entry.slug, "poster": None})
    return {**entry.model_dump(mode="json"), "title": info["title"], "poster": info["poster"]}


@routes.get("/api/schedule")
def get_schedule(app: App, query: dict[str, str]) -> dict[str, Any]:
    today = dt.date.today()
    start = dt.date.fromisoformat(query["start"]) if query.get("start") else today
    entries = schedule.load_schedule(app.root)
    reels = {s: _reel_info(app.root, s) for s in slugs(app.root)}
    days = []
    for i in range(7):
        day = start + dt.timedelta(days=i)
        key = day.isoformat()
        days.append({"date": key, "label": f"{day:%a} {day:%b} {day.day}", "today": day == today,
                     "entries": [_entry_view(e, reels) for e in entries if e.when.startswith(key)]})
    times, source = suggest_slots(app.root)
    s = load_settings(app.root)
    return {"ok": True, "start": start.isoformat(), "days": days, "slots": times, "slots_source": source,
            "next_slot": schedule.next_free_slot(entries, times, dt.datetime.now()), "reels": list(reels.values()),
            "platforms": list(PLATFORMS), "default_platforms": s.default_platforms,
            "postiz_ready": bool(s.postiz.api_key), "channels": sorted(s.postiz.channels)}


@routes.post("/api/schedule/add")
def add_entry(app: App, body: dict[str, Any]) -> dict[str, Any]:
    platforms = body.get("platforms") or []
    if not isinstance(platforms, list):
        raise ValueError("platforms must be a list")
    with app.lock:
        entry = schedule.add(app.root, str(body.get("slug", "")), platforms, body.get("when") or None,
                             channel=str(body.get("channel", "postiz")), note=str(body.get("note", "")))
    return {"ok": True, "entry": entry.model_dump(mode="json")}


@routes.post("/api/schedule/update")
def update_entry(app: App, body: dict[str, Any]) -> dict[str, Any]:
    changes = {k: v for k, v in body.items() if k != "id"}
    with app.lock:
        entries = schedule.load_schedule(app.root)
        new = schedule.apply_update(schedule.find(entries, str(body.get("id"))), changes)
        schedule.save_schedule(app.root, schedule.replace(entries, new))
    return {"ok": True, "entry": new.model_dump(mode="json")}


@routes.post("/api/schedule/delete")
def delete_entry(app: App, body: dict[str, Any]) -> dict[str, Any]:
    entry_id = str(body.get("id"))
    with app.lock:
        entry = schedule.find(schedule.load_schedule(app.root), entry_id)
    if entry.postiz and entry.status == "queued":
        schedule.cancel_in_postiz(app.root, entry)  # network: outside the lock
    with app.lock:
        schedule.save_schedule(app.root, [e for e in schedule.load_schedule(app.root) if e.id != entry_id])
    return {"ok": True}


@routes.post("/api/schedule/postiz")
def send_entry(app: App, body: dict[str, Any]) -> dict[str, Any]:
    entry_id, now = str(body.get("id")), bool(body.get("now"))
    with app.lock:
        entry = schedule.find(schedule.load_schedule(app.root), entry_id)
    if entry.status == "posted" or (entry.status == "queued" and entry.postiz):
        raise ValueError("This post is already sent")

    def work(job: Any) -> dict[str, Any]:
        job.write(f"Uploading {entry.slug} to Postiz")
        sent = schedule.send_to_postiz(app.root, entry, now=now)  # the upload runs without the lock
        with app.lock:
            entries = schedule.load_schedule(app.root)
            schedule.find(entries, entry_id)  # deleted meanwhile: the job fails with that message
            schedule.save_schedule(app.root, schedule.replace(entries, sent))
        if sent.status == "failed":
            return {"ok": False, "errors": [sent.error]}
        return {"ok": True, "message": "Posted" if sent.status == "posted" else "Queued in Postiz",
                "entry": sent.model_dump(mode="json")}

    return {"ok": True, "job": app.jobs.start("postiz", entry_id, work, POSTIZ_TIMEOUT_S).view()}


@routes.post("/api/schedule/manual")
def manual_post(app: App, body: dict[str, Any]) -> dict[str, Any]:
    with app.lock:
        entry = schedule.find(schedule.load_schedule(app.root), str(body.get("id")))
    folder = reel_dir(app.root, entry.slug)
    spec = load_spec(folder / "spec.json")
    if not (folder / "out/reel.mp4").is_file():
        raise ValueError("Render the reel first")
    agents.open_path(folder / "out")
    return {"ok": True, "caption": caption_text(spec), "first_comment": spec.post.first_comment or ""}


def settings_view(s: Settings) -> dict[str, Any]:
    key = s.postiz.api_key
    return {"default_platforms": s.default_platforms, "slots": s.slots,
            "postiz": {"base_url": s.postiz.base_url, "key_hint": f"••••{key[-4:]}" if key else "",
                       "channels": {p: c.model_dump() for p, c in s.postiz.channels.items()},
                       "tiktok_method": s.postiz.tiktok_method, "tiktok_privacy": s.postiz.tiktok_privacy,
                       "youtube_privacy": s.postiz.youtube_privacy}}


@routes.get("/api/settings")
def get_settings(app: App, query: dict[str, str]) -> dict[str, Any]:
    return {"ok": True, **settings_view(load_settings(app.root))}


@routes.post("/api/settings")
def set_settings(app: App, body: dict[str, Any]) -> dict[str, Any]:
    given = body.get("postiz") or {}
    if not isinstance(given, dict):
        raise ValueError("postiz must be an object")
    with app.lock:
        data = load_settings(app.root).model_dump()
        data["postiz"].update({k: v for k, v in given.items() if k in POSTIZ_FIELDS})
        key = str(given.get("api_key") or "").strip()
        if key:
            data["postiz"]["api_key"] = key
        if given.get("clear_key"):
            data["postiz"]["api_key"] = ""
        for name in ("default_platforms", "slots"):
            if name in body:
                data[name] = body[name]
        new = Settings.model_validate(data)
        save_settings(app.root, new)
    return {"ok": True, **settings_view(new)}


@routes.post("/api/postiz/channels")
def postiz_channels(app: App, body: dict[str, Any]) -> dict[str, Any]:
    found = postiz.Client(load_settings(app.root).postiz).integrations()
    return {"ok": True, "channels": [c for c in found if c["platform"]]}
```

In `reelcut/studio/app.py` set:

```python
PAGE_MODULES: tuple[str, ...] = ("api_reels", "api_media", "api_schedule")
```

- [ ] **Step 4: Run the tests**

Run: `uv run pytest tests/test_studio_schedule_api.py -q`
Expected: all PASS.

- [ ] **Step 5: Write the Schedule page**

Create `reelcut/studio/ui/schedule.js`:

```js
"use strict";
(() => {
  const S = { data: null, start: null, built: false, sig: "", entry: null };
  const view = () => $("#view-schedule");
  const iso = (d) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
  const shift = (days) => { const d = new Date(S.start + "T00:00"); d.setDate(d.getDate() + days); S.start = iso(d); };
  const checks = (name, all, on) => all.map((p) => `<label class="inline"><input type="checkbox" name="${name}" value="${p}" ${on.includes(p) ? "checked" : ""}>${p}</label>`).join("");
  const checked = (form, name) => $$(`input[name=${name}]:checked`, form).map((i) => i.value);

  function build() {
    view().innerHTML = `<div class="page">
      <div class="row"><b>Schedule</b><button id="sch-prev" class="ghost">‹</button><span id="sch-range" class="muted small"></span>
        <button id="sch-next" class="ghost">›</button><button id="sch-today">Today</button><span class="spacer"></span>
        <span id="sch-slots" class="muted small"></span><button id="sch-add" class="primary">Plan a post</button><button id="sch-settings">Settings</button></div>
      <p id="sch-postiz" class="small warn" hidden>No Postiz API key yet: open Settings to post through Postiz. Manual posting works without it.</p>
      <div class="week" id="sch-week" style="margin-top:12px"></div>
    </div>
    <dialog id="sch-add-dlg"><form method="dialog" id="sch-add-form">
      <h2>Plan a post</h2>
      <label>Reel</label><select name="slug" id="sch-add-reel"></select>
      <label>When</label><input type="datetime-local" name="when" id="sch-add-when" required>
      <div id="sch-add-hint" class="small muted"></div>
      <label>Platforms</label><div id="sch-add-platforms"></div>
      <label>How</label><select name="channel"><option value="postiz">Through Postiz</option><option value="manual">I'll post it myself</option></select>
      <label>Note</label><input name="note">
      <div class="row" style="margin-top:14px"><span class="spacer"></span><button value="cancel" formnovalidate>Cancel</button><button value="ok" class="primary">Plan</button></div>
    </form></dialog>
    <dialog id="sch-entry-dlg"><div id="sch-entry"></div></dialog>
    <dialog id="sch-set-dlg"><form method="dialog" id="sch-set-form">
      <h2>Postiz</h2>
      <label>API URL</label><input name="base_url">
      <label>API key <span id="sch-key-hint" class="muted"></span></label><input name="api_key" type="password" placeholder="Leave blank to keep the saved key" autocomplete="off">
      <div class="row" style="margin-top:6px"><button type="button" id="sch-load-channels">Load channels</button><span class="muted small">Saves the key first, then asks Postiz</span></div>
      <div id="sch-channels"></div>
      <div class="grid3">
        <div><label>TikTok sends as</label><select name="tiktok_method"><option value="UPLOAD">Draft in the TikTok inbox</option><option value="DIRECT_POST">Direct post</option></select></div>
        <div><label>TikTok privacy</label><select name="tiktok_privacy"><option>PUBLIC_TO_EVERYONE</option><option>MUTUAL_FOLLOW_FRIENDS</option><option>FOLLOWER_OF_CREATOR</option><option>SELF_ONLY</option></select></div>
        <div><label>YouTube privacy</label><select name="youtube_privacy"><option>public</option><option>unlisted</option><option>private</option></select></div>
      </div>
      <h2>Posting</h2>
      <label>Default platforms</label><div id="sch-set-platforms"></div>
      <label>Posting times (HH:MM, comma separated; used until Results knows better)</label><input name="slots">
      <div class="row" style="margin-top:14px"><button type="button" class="danger" id="sch-clear-key">Forget the key</button><span class="spacer"></span><button value="cancel" formnovalidate>Close</button><button value="ok" class="primary">Save</button></div>
    </form></dialog>`;
    $("#sch-prev").onclick = () => { shift(-7); load(true); };
    $("#sch-next").onclick = () => { shift(7); load(true); };
    $("#sch-today").onclick = () => { S.start = iso(new Date()); load(true); };
    $("#sch-add").onclick = () => openAdd();
    $("#sch-settings").onclick = () => openSettings().catch((e) => toast(e.message, true));
    $("#sch-week").onclick = (e) => {
      const el = e.target.closest("[data-entry]");
      if (el) openEntry(el.dataset.entry);
      const day = e.target.closest("[data-add-day]");
      if (day && !el) openAdd(day.dataset.addDay);
    };
    $("#sch-add-dlg").addEventListener("close", () => { if ($("#sch-add-dlg").returnValue === "ok") submitAdd(); });
    $("#sch-set-dlg").addEventListener("close", () => { if ($("#sch-set-dlg").returnValue === "ok") saveSettings().catch((e) => toast(e.message, true)); });
    $("#sch-load-channels").onclick = (e) => busy(e.currentTarget, loadChannels);
    $("#sch-clear-key").onclick = (e) => busy(e.currentTarget, async () => {
      await post("/api/settings", { postiz: { clear_key: true } });
      toast("Key forgotten");
      await openSettings();
    });
    S.start = iso(new Date());
    S.built = true;
  }

  async function load(force = false) {
    const d = await api(`/api/schedule?start=${S.start}`);
    const sig = JSON.stringify(d);
    if (!force && sig === S.sig) return;
    S.sig = sig;
    S.data = d;
    render();
  }

  function render() {
    const d = S.data;
    $("#sch-range").textContent = `${d.days[0].label} – ${d.days[6].label}`;
    $("#sch-slots").textContent = `Best times${d.slots_source === "performance" ? " (from your results)" : ""}: ${d.slots.join(", ")}`;
    $("#sch-postiz").hidden = d.postiz_ready;
    $("#sch-week").innerHTML = d.days.map((day) => `<div class="day ${day.today ? "today" : ""}">
      <h3>${esc(day.label)}</h3>
      ${day.entries.map((e) => `<div class="entry" data-entry="${esc(e.id)}">
        <div class="row"><b>${esc(e.when.slice(11))}</b><span class="badge ${esc(e.status)}">${esc(e.status)}</span></div>
        <div>${esc(e.title)}</div><div class="muted">${esc(e.platforms.join(", "))}${e.channel === "manual" ? " · manual" : ""}</div>
      </div>`).join("")}
      <button class="ghost small" data-add-day="${day.date}">+ plan</button></div>`).join("");
  }

  function findEntry(id) {
    for (const day of S.data.days) for (const e of day.entries) if (e.id === id) return e;
    return null;
  }

  function openAdd(date) {
    const d = S.data;
    if (!d.reels.length) { toast("Make a reel first", true); return; }
    $("#sch-add-reel").innerHTML = d.reels.map((r) => `<option value="${esc(r.slug)}">${esc(r.title)}${r.rendered ? "" : " (not rendered)"}</option>`).join("");
    $("#sch-add-when").value = date ? `${date}T${d.slots[0]}` : d.next_slot;
    $("#sch-add-hint").textContent = `Next free posting time: ${d.next_slot.replace("T", " ")}`;
    $("#sch-add-platforms").innerHTML = checks("platform", d.platforms, d.default_platforms);
    $("#sch-add-dlg").showModal();
  }

  async function submitAdd() {
    const f = $("#sch-add-form");
    try {
      await post("/api/schedule/add", { slug: f.slug.value, when: f.when.value, platforms: checked(f, "platform"), channel: f.channel.value, note: f.note.value });
      toast("Planned");
      await load(true);
    } catch (e) { toast(e.message, true); }
  }

  function openEntry(id) {
    const e = findEntry(id);
    if (!e) return;
    S.entry = e;
    const sent = e.status === "posted" || (e.status === "queued" && e.postiz.length);
    const postizBtns = sent ? "" : `<button data-act="schedule" class="primary">Schedule via Postiz</button><button data-act="now">Post now</button>`;
    $("#sch-entry").innerHTML = `<div class="row">${e.poster ? `<div class="thumb" style="background-image:url('${esc(e.poster)}')"></div>` : ""}
        <div><b>${esc(e.title)}</b><div class="muted small">${esc(e.when.replace("T", " "))} · ${esc(e.platforms.join(", "))}</div></div>
        <span class="spacer"></span><span class="badge ${esc(e.status)}">${esc(e.status)}</span></div>
      ${e.error ? `<p class="err small">${esc(e.error)}</p>` : ""}
      <label>When</label><input type="datetime-local" id="sch-e-when" value="${esc(e.when)}" ${sent ? "disabled" : ""}>
      <label>Note</label><input id="sch-e-note" value="${esc(e.note)}">
      <div class="row" style="margin-top:10px">${postizBtns}<button data-act="manual">Post it myself</button>
        ${e.status !== "posted" ? '<button data-act="posted">Mark as posted</button>' : ""}</div>
      <h2>History</h2><div class="events">${e.events.map((v) => `<div><span class="muted">${esc(v.at.replace("T", " "))}</span> ${esc(v.text)}</div>`).join("")}</div>
      <div class="row" style="margin-top:14px"><button data-act="delete" class="danger">${e.status === "queued" && e.postiz.length ? "Cancel in Postiz and remove" : "Remove"}</button>
        <span class="spacer"></span><button data-act="close">Close</button><button data-act="save" class="primary">Save</button></div>`;
    $("#sch-entry").onclick = (ev) => { const b = ev.target.closest("button[data-act]"); if (b) entryAction(b); };
    if (!$("#sch-entry-dlg").open) $("#sch-entry-dlg").showModal();
  }

  async function entryAction(btn) {
    const e = S.entry, act = btn.dataset.act;
    if (act === "close") { $("#sch-entry-dlg").close(); return; }
    await busy(btn, async () => {
      if (act === "save") {
        const changes = { id: e.id, note: $("#sch-e-note").value };
        if (!$("#sch-e-when").disabled && $("#sch-e-when").value !== e.when) changes.when = $("#sch-e-when").value;
        await post("/api/schedule/update", changes);
        toast("Saved");
      } else if (act === "posted") {
        await post("/api/schedule/update", { id: e.id, status: "posted" });
        toast("Marked as posted. Log its views on the Results page later.");
      } else if (act === "delete") {
        if (!confirm("Remove this post from the schedule?")) return;
        await post("/api/schedule/delete", { id: e.id });
        $("#sch-entry-dlg").close();
        toast("Removed");
      } else if (act === "manual") {
        const j = await post("/api/schedule/manual", { id: e.id });
        await copyText(j.caption);
        toast(`Caption copied and the folder is open${j.first_comment ? ". First comment: " + j.first_comment : ""}`);
      } else if (act === "schedule" || act === "now") {
        if (act === "now" && !confirm(`Post "${e.title}" to ${e.platforms.join(", ")} right now?`)) return;
        const { job } = await post("/api/schedule/postiz", { id: e.id, now: act === "now" });
        toast("Uploading to Postiz…");
        const done = await watchJob(job.id);
        if (done.status === "done") toast(done.message || "Sent");
        else toast(done.message || "Postiz failed", true);
      }
      await load(true);
      const fresh = findEntry(e.id);
      if (fresh && $("#sch-entry-dlg").open) openEntry(e.id);
      else if (!fresh) $("#sch-entry-dlg").close();
    });
  }

  async function openSettings() {
    const s = await api("/api/settings");
    const f = $("#sch-set-form");
    f.base_url.value = s.postiz.base_url;
    f.api_key.value = "";
    $("#sch-key-hint").textContent = s.postiz.key_hint ? `(saved: ${s.postiz.key_hint})` : "(none saved)";
    f.tiktok_method.value = s.postiz.tiktok_method;
    f.tiktok_privacy.value = s.postiz.tiktok_privacy;
    f.youtube_privacy.value = s.postiz.youtube_privacy;
    f.slots.value = s.slots.join(", ");
    $("#sch-set-platforms").innerHTML = checks("dplatform", S.data.platforms, s.default_platforms);
    S.channels = s.postiz.channels;
    renderChannels(null);
    if (!$("#sch-set-dlg").open) $("#sch-set-dlg").showModal();
  }

  function renderChannels(found) {
    const plats = S.data.platforms;
    $("#sch-channels").innerHTML = `<div class="grid2">${plats.map((p) => {
      const saved = S.channels[p];
      const opts = (found || []).filter((c) => c.platform === p && !c.disabled);
      const choices = opts.length ? opts : saved ? [{ id: saved.id, name: saved.name }] : [];
      return `<div><label>${p}</label><select data-channel="${p}"><option value="">Not connected</option>${choices.map((c) => `<option value="${esc(c.id)}" data-name="${esc(c.name)}" ${saved && saved.id === c.id ? "selected" : ""}>${esc(c.name || c.id)}</option>`).join("")}</select></div>`;
    }).join("")}</div>`;
  }

  async function loadChannels() {
    const f = $("#sch-set-form");
    if (f.api_key.value.trim() || f.base_url.value.trim()) await post("/api/settings", { postiz: { api_key: f.api_key.value, base_url: f.base_url.value } });
    const { channels } = await post("/api/postiz/channels", {});
    renderChannels(channels);
    toast(`${channels.length} channel${channels.length === 1 ? "" : "s"} found`);
  }

  async function saveSettings() {
    const f = $("#sch-set-form");
    const channels = {};
    $$("select[data-channel]", f).forEach((sel) => {
      if (sel.value) channels[sel.dataset.channel] = { id: sel.value, name: sel.selectedOptions[0].dataset.name || "" };
    });
    await post("/api/settings", {
      postiz: { base_url: f.base_url.value, api_key: f.api_key.value, channels, tiktok_method: f.tiktok_method.value, tiktok_privacy: f.tiktok_privacy.value, youtube_privacy: f.youtube_privacy.value },
      default_platforms: checked(f, "dplatform"),
      slots: f.slots.value.split(",").map((s) => s.trim()).filter(Boolean),
    });
    toast("Settings saved");
    await load(true);
  }

  Pages.schedule = {
    show() { if (!S.built) build(); load(true).catch((e) => toast(e.message, true)); },
    tick() { if (S.built && !$("dialog[open]")) load().catch(() => {}); },
  };
})();
```

In `reelcut/studio/ui/index.html`, add after the media script tag:

```html
<script src="/ui/schedule.js"></script>
```

- [ ] **Step 6: Run the tests**

Run: `uv run pytest tests/test_studio_schedule_api.py tests/test_studio_ui.py tests/test_studio_app.py -q`
Expected: all PASS (the UI test runs `node --check` on `schedule.js` and finds its script tag).

- [ ] **Step 7: Commit**

```bash
git add reelcut/studio/api_schedule.py reelcut/studio/app.py reelcut/studio/ui tests/test_studio_schedule_api.py
git commit -m "Reel Studio: Schedule page with the week, Postiz sending, manual posting and settings" -m "Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```

---

### Task 12: Results page (per platform, per reel, verdicts, top hooks)

**Files:**
- Create: `reelcut/studio/results.py`, `reelcut/studio/api_results.py`, `reelcut/studio/ui/results.js`
- Modify: `reelcut/studio/app.py` (`PAGE_MODULES`), `reelcut/studio/ui/index.html` (script tag)
- Test: `tests/test_studio_results.py`

**Interfaces:**
- Consumes: `performance.LogEntry/latest/load_log/suggest_slots/make_entry/append`.
- Produces:
  - `results.MIN_POSTS = 3`, `results.verdict(views, median) -> "winner"|"solid"|"below par"|"flop"|None`, `results.median_views(posts) -> float | None`, `results.per_post(posts) -> list[dict]` (each log field + `verdict`, `ratio`), `results.per_platform(posts) -> list[{platform, posts, views, avg_views, likes, best}]`, `results.per_reel(posts) -> list[{slug, title, hook, platforms, views, likes, comments, shares}]`, `results.top_hooks(posts, n=5) -> list[{hook, slug, platform, views}]`, `results.summary(root) -> dict` (`posts, platforms, reels, hooks, median, best_times, best_times_source, needs`).
  - Routes: `GET /api/results` → `summary`; `POST /api/log {slug, views, platform?, likes?, comments?, shares?, date?}` → `{entry}`.
  - `PAGE_MODULES = ("api_reels", "api_media", "api_schedule", "api_results")`.

- [ ] **Step 1: Write the failing tests**

Create `tests/test_studio_results.py`:

```python
import pytest

from reelcut.studio import results
from reelcut.studio.performance import LogEntry, append, load_log
from reelcut.studio.spec import ReelSpec, save_spec


def row(slug, views, platform="tiktok", hook="", likes=0, posted_at=None):
    return LogEntry(slug=slug, platform=platform, views=views, likes=likes, date="2026-12-06", hook=hook,
                    title=slug.upper(), posted_at=posted_at)


@pytest.mark.parametrize("views,expected", [(2000, "winner"), (1999, "solid"), (800, "solid"), (799, "below par"),
                                            (400, "below par"), (399, "flop"), (0, "flop")])
def test_verdict_thresholds(views, expected):
    assert results.verdict(views, 1000) == expected


def test_verdict_edges():
    assert results.verdict(10, None) is None
    assert results.verdict(0, 0) == "solid" and results.verdict(5, 0) == "winner"


def test_no_verdicts_until_three_posts():
    two = [row("a", 100), row("b", 900)]
    assert results.median_views(two) is None
    assert {p["verdict"] for p in results.per_post(two)} == {None}


def test_per_post_verdicts():
    posts = [row("a", 100), row("b", 1000), row("c", 2500, platform="youtube")]
    by_slug = {p["slug"]: p for p in results.per_post(posts)}
    assert results.median_views(posts) == 1000
    assert (by_slug["a"]["verdict"], by_slug["b"]["verdict"], by_slug["c"]["verdict"]) == ("flop", "solid", "winner")
    assert by_slug["c"]["ratio"] == 2.5


def test_per_platform_and_per_reel():
    posts = [row("a", 100, likes=5), row("b", 300), row("a", 1000, platform="youtube", likes=50)]
    assert results.per_platform(posts) == [
        {"platform": "youtube", "posts": 1, "views": 1000, "avg_views": 1000, "likes": 50, "best": "a"},
        {"platform": "tiktok", "posts": 2, "views": 400, "avg_views": 200, "likes": 5, "best": "b"}]
    reels = results.per_reel(posts)
    assert [(r["slug"], r["views"], r["likes"], r["platforms"]) for r in reels] == [
        ("a", 1100, 55, ["tiktok", "youtube"]), ("b", 300, 0, ["tiktok"])]
    assert reels[0]["title"] == "A"


def test_top_hooks_are_unique_and_ranked():
    posts = [row("a", 100, hook="Same hook"), row("b", 900, hook="Same hook"), row("c", 500, hook="Other"), row("d", 50)]
    assert results.top_hooks(posts) == [{"hook": "Same hook", "slug": "b", "platform": "tiktok", "views": 900},
                                        {"hook": "Other", "slug": "c", "platform": "tiktok", "views": 500}]
    assert len(results.top_hooks(posts, n=1)) == 1


def test_summary_uses_the_latest_numbers(studio):
    append(studio, row("a", 100))
    append(studio, row("a", 700))
    s = results.summary(studio)
    assert [p["views"] for p in s["posts"]] == [700]
    assert s["needs"] == 2 and s["median"] is None
    assert (s["best_times"], s["best_times_source"]) == (["09:00", "12:30", "19:00"], "settings")


def test_results_api(client, studio):
    folder = studio / "reels/demo"
    folder.mkdir(parents=True)
    save_spec(folder, ReelSpec(title="Demo", platform="youtube", texts=[{"text": "Watch this", "at": 0.0}]), revision=False)
    status, data = client.post("/api/log", {"slug": "demo", "views": "1500", "likes": 40, "date": "2026-12-05"})
    assert status == 200 and data["entry"]["platform"] == "youtube" and data["entry"]["views"] == 1500
    assert data["entry"]["hook"] == "Watch this"
    assert load_log(studio)[0].likes == 40
    status, data = client.get("/api/results")
    assert status == 200 and data["reels"][0]["slug"] == "demo" and data["hooks"][0]["hook"] == "Watch this"
    assert client.post("/api/log", {"slug": "demo", "views": -3})[0] == 400
    assert client.post("/api/log", {"slug": "demo"})[0] == 400
    assert client.post("/api/log", {"slug": "nope", "views": 3})[0] == 400
```

- [ ] **Step 2: Run them to see them fail**

Run: `uv run pytest tests/test_studio_results.py -q`
Expected: FAIL with `ImportError` (no `reelcut.studio.results`).

- [ ] **Step 3: Write the results module**

Create `reelcut/studio/results.py`:

```python
"""Results: numbers per platform and per reel, a verdict per post against the median, top hooks."""

from __future__ import annotations

import statistics
from pathlib import Path
from typing import Any

from .performance import LogEntry, latest, load_log, suggest_slots

MIN_POSTS = 3  # verdicts need a median worth comparing against


def verdict(views: int, median: float | None) -> str | None:
    if median is None:
        return None
    if median <= 0:
        return "winner" if views > 0 else "solid"
    ratio = views / median
    if ratio >= 2:
        return "winner"
    if ratio >= 0.8:
        return "solid"
    if ratio >= 0.4:
        return "below par"
    return "flop"


def median_views(posts: list[LogEntry]) -> float | None:
    return statistics.median(p.views for p in posts) if len(posts) >= MIN_POSTS else None


def per_post(posts: list[LogEntry]) -> list[dict[str, Any]]:
    med = median_views(posts)
    rows = [{**p.model_dump(), "verdict": verdict(p.views, med), "ratio": round(p.views / med, 2) if med else None}
            for p in posts]
    return sorted(rows, key=lambda r: r["posted_at"] or r["date"], reverse=True)


def per_platform(posts: list[LogEntry]) -> list[dict[str, Any]]:
    out = []
    for platform in sorted({p.platform for p in posts}):
        mine = [p for p in posts if p.platform == platform]
        views = sum(p.views for p in mine)
        out.append({"platform": platform, "posts": len(mine), "views": views, "avg_views": round(views / len(mine)),
                    "likes": sum(p.likes for p in mine), "best": max(mine, key=lambda p: p.views).slug})
    return sorted(out, key=lambda r: -r["views"])


def per_reel(posts: list[LogEntry]) -> list[dict[str, Any]]:
    by_slug: dict[str, dict[str, Any]] = {}
    for p in posts:
        r = by_slug.setdefault(p.slug, {"slug": p.slug, "title": p.title, "hook": p.hook, "platforms": [],
                                        "views": 0, "likes": 0, "comments": 0, "shares": 0})
        r["platforms"].append(p.platform)
        for key in ("views", "likes", "comments", "shares"):
            r[key] += getattr(p, key)
    for r in by_slug.values():
        r["platforms"].sort()
    return sorted(by_slug.values(), key=lambda r: (-r["views"], r["slug"]))


def top_hooks(posts: list[LogEntry], n: int = 5) -> list[dict[str, Any]]:
    seen: set[str] = set()
    out = []
    for p in sorted(posts, key=lambda p: -p.views):
        if not p.hook or p.hook in seen:
            continue
        seen.add(p.hook)
        out.append({"hook": p.hook, "slug": p.slug, "platform": p.platform, "views": p.views})
        if len(out) == n:
            break
    return out


def summary(root: Path) -> dict[str, Any]:
    posts = latest(load_log(root))
    times, source = suggest_slots(root)
    return {"posts": per_post(posts), "platforms": per_platform(posts), "reels": per_reel(posts),
            "hooks": top_hooks(posts), "median": median_views(posts), "best_times": times,
            "best_times_source": source, "needs": max(0, MIN_POSTS - len(posts))}
```

- [ ] **Step 4: Write the Results API**

Create `reelcut/studio/api_results.py`:

```python
"""Results page API: the numbers, and logging a post's views from the window."""

from __future__ import annotations

from typing import Any

from . import results, routes
from .performance import append, make_entry
from .routes import App


@routes.get("/api/results")
def get_results(app: App, query: dict[str, str]) -> dict[str, Any]:
    return {"ok": True, **results.summary(app.root)}


@routes.post("/api/log")
def log_numbers(app: App, body: dict[str, Any]) -> dict[str, Any]:
    if body.get("views") in (None, ""):
        raise ValueError("views is required")
    with app.lock:
        entry = make_entry(app.root, str(body.get("slug", "")), body["views"], platform=body.get("platform") or None,
                           likes=body.get("likes") or 0, comments=body.get("comments") or 0,
                           shares=body.get("shares") or 0, date=body.get("date") or None)
        append(app.root, entry)
    return {"ok": True, "entry": entry.model_dump()}
```

`LogEntry` validates every number (pydantic turns `"1500"` into 1500 and refuses negatives), so bad input answers 400.

In `reelcut/studio/app.py` set:

```python
PAGE_MODULES: tuple[str, ...] = ("api_reels", "api_media", "api_schedule", "api_results")
```

- [ ] **Step 5: Run the tests**

Run: `uv run pytest tests/test_studio_results.py -q`
Expected: all PASS.

- [ ] **Step 6: Write the Results page**

Create `reelcut/studio/ui/results.js`:

```js
"use strict";
(() => {
  const R = { built: false, sig: "" };
  const view = () => $("#view-results");
  const n = (x) => Number(x || 0).toLocaleString();
  const verdictBadge = (v) => (v ? `<span class="badge ${v === "winner" ? "posted" : v === "solid" ? "rendered" : v === "flop" ? "failed" : "linted"}">${esc(v)}</span>` : '<span class="muted small">-</span>');

  function build() {
    view().innerHTML = `<div class="page">
      <div class="row"><b>Results</b><span class="spacer"></span><span id="res-times" class="muted small"></span></div>
      <div class="card" style="margin:12px 0">
        <b class="small">Log a post's numbers</b>
        <form id="res-log" class="row" style="margin-top:6px">
          <select name="slug" id="res-reel" style="width:220px"></select>
          <select name="platform"><option value="">reel's platform</option><option>instagram</option><option>tiktok</option><option>youtube</option><option>facebook</option></select>
          <input name="views" type="number" min="0" placeholder="views" style="width:110px" required>
          <input name="likes" type="number" min="0" placeholder="likes" style="width:90px">
          <input name="comments" type="number" min="0" placeholder="comments" style="width:100px">
          <input name="shares" type="number" min="0" placeholder="shares" style="width:90px">
          <button class="primary">Log</button>
        </form>
        <p class="muted small">Logging the same reel and platform again replaces its numbers. <code>reelcut log &lt;slug&gt; &lt;views&gt;</code> does the same from a terminal.</p>
      </div>
      <p id="res-needs" class="muted"></p>
      <h2>Platforms</h2><table><thead><tr><th>Platform</th><th class="num">Posts</th><th class="num">Views</th><th class="num">Average</th><th class="num">Likes</th><th>Best reel</th></tr></thead><tbody id="res-platforms"></tbody></table>
      <h2>Top hooks</h2><div id="res-hooks"></div>
      <h2>Posts</h2><table><thead><tr><th>Reel</th><th>Platform</th><th>Posted</th><th class="num">Views</th><th class="num">Likes</th><th class="num">vs median</th><th>Verdict</th></tr></thead><tbody id="res-posts"></tbody></table>
      <h2>Reels</h2><table><thead><tr><th>Reel</th><th>Hook</th><th>Platforms</th><th class="num">Views</th><th class="num">Likes</th><th class="num">Comments</th><th class="num">Shares</th></tr></thead><tbody id="res-reels"></tbody></table>
    </div>`;
    $("#res-log").onsubmit = (e) => {
      e.preventDefault();
      const f = e.currentTarget;
      busy(f.querySelector("button"), async () => {
        const body = { slug: f.slug.value, platform: f.platform.value, views: f.views.value, likes: f.likes.value, comments: f.comments.value, shares: f.shares.value };
        const { entry } = await post("/api/log", body);
        toast(`Logged ${n(entry.views)} views for ${entry.slug} on ${entry.platform}`);
        f.views.value = f.likes.value = f.comments.value = f.shares.value = "";
        await load(true);
      });
    };
    R.built = true;
  }

  async function load(force = false) {
    const [d, reels] = await Promise.all([api("/api/results"), api("/api/reels")]);
    const sig = JSON.stringify([d, reels.reels.map((r) => r.slug)]);
    if (!force && sig === R.sig) return;
    R.sig = sig;
    const chosen = $("#res-reel").value;
    $("#res-reel").innerHTML = reels.reels.map((r) => `<option value="${esc(r.slug)}">${esc(r.title)}</option>`).join("");
    if (chosen) $("#res-reel").value = chosen;
    $("#res-times").textContent = `Best posting times${d.best_times_source === "performance" ? "" : " (defaults until 3 posts have a time)"}: ${d.best_times.join(", ")}`;
    $("#res-needs").textContent = d.needs ? `Log ${d.needs} more post${d.needs > 1 ? "s" : ""} to get verdicts (they compare each post with the median).` : `Median: ${n(d.median)} views.`;
    $("#res-platforms").innerHTML = d.platforms.map((p) => `<tr><td>${esc(p.platform)}</td><td class="num">${p.posts}</td><td class="num">${n(p.views)}</td><td class="num">${n(p.avg_views)}</td><td class="num">${n(p.likes)}</td><td>${esc(p.best)}</td></tr>`).join("") || '<tr><td colspan="6" class="muted">Nothing logged yet.</td></tr>';
    $("#res-hooks").innerHTML = d.hooks.map((h) => `<div class="issue"><b>${n(h.views)}</b> · ${esc(h.hook)} <span class="muted">(${esc(h.slug)}, ${esc(h.platform)})</span></div>`).join("") || '<p class="muted small">Hooks show once posts are logged.</p>';
    $("#res-posts").innerHTML = d.posts.map((p) => `<tr><td>${esc(p.title || p.slug)}</td><td>${esc(p.platform)}</td><td>${esc((p.posted_at || p.date).replace("T", " "))}</td><td class="num">${n(p.views)}</td><td class="num">${n(p.likes)}</td><td class="num">${p.ratio === null ? "" : p.ratio + "×"}</td><td>${verdictBadge(p.verdict)}</td></tr>`).join("");
    $("#res-reels").innerHTML = d.reels.map((r) => `<tr><td>${esc(r.title || r.slug)}</td><td class="small">${esc(r.hook)}</td><td>${esc(r.platforms.join(", "))}</td><td class="num">${n(r.views)}</td><td class="num">${n(r.likes)}</td><td class="num">${n(r.comments)}</td><td class="num">${n(r.shares)}</td></tr>`).join("");
  }

  Pages.results = {
    show() { if (!R.built) build(); load(true).catch((e) => toast(e.message, true)); },
    tick() { if (R.built && document.activeElement.tagName !== "INPUT") load().catch(() => {}); },
  };
})();
```

In `reelcut/studio/ui/index.html`, add after the schedule script tag:

```html
<script src="/ui/results.js"></script>
```

- [ ] **Step 7: Run the tests**

Run: `uv run pytest tests/test_studio_results.py tests/test_studio_ui.py -q`
Expected: all PASS.

- [ ] **Step 8: Commit**

```bash
git add reelcut/studio/results.py reelcut/studio/api_results.py reelcut/studio/app.py reelcut/studio/ui tests/test_studio_results.py
git commit -m "Reel Studio: Results page with per-platform and per-reel numbers, verdicts and top hooks" -m "Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```

---

### Task 13: The context pack and the workspace AGENTS.md

**Files:**
- Create: `reelcut/studio/context.py`
- Modify: `reelcut/studio/commands.py` (`context`), `reelcut/studio/app.py` (`serve` writes AGENTS.md)
- Test: `tests/test_studio_context.py`

**Interfaces:**
- Consumes: `spec.ReelSpec`, `lint.MAX_SECONDS/CAPTION_LIMIT/HASHTAG_LIMIT/safe_zone`, `core.constants` (FILTERS, TEXT_STYLES, ANIMATIONS, CAPTION_STYLES, TRANSITIONS, MOTIONS), `api_media.media_files/_file_item`, `results.per_post/top_hooks/median_views`, `performance.latest/load_log/suggest_slots`, `schedule.load_schedule`, `agents.REELCUT`, `workspace.slugs/reel_dir`.
- Produces:
  - `context.EXAMPLE: dict` (a valid example spec), `context.AGENTS_MD: str`, `context.build_pack(root) -> str`, `context.write_pack(root) -> Path` (`.context/pack.md`), `context.ensure_agents_md(root) -> list[Path]` (writes `AGENTS.md` and `CLAUDE.md` in the workspace only when missing; returns what it wrote).
  - CLI: `reelcut context` (writes the pack, also makes AGENTS.md/CLAUDE.md if missing, prints the pack path).

- [ ] **Step 1: Write the failing tests**

Create `tests/test_studio_context.py`:

```python
import json
import shutil

from reelcut.cli import main
from reelcut.studio import context
from reelcut.studio.agents import REELCUT
from reelcut.studio.performance import LogEntry, append
from reelcut.studio.schedule import ScheduleEntry, save_schedule
from reelcut.studio.spec import ReelSpec, save_spec


def test_the_example_is_a_valid_spec():
    spec = ReelSpec.model_validate(context.EXAMPLE)
    assert spec.clips and spec.texts and spec.captions.source == "words.json"


def test_pack_on_an_empty_workspace(studio):
    pack = context.build_pack(studio)
    for heading in ("# Reel Studio context pack", "## How to work", "## Your notes", "## Reel spec JSON schema",
                    "## Example spec", "## Allowed values", "## Platforms: safe zones and limits", "## Media",
                    "## What performed", "## Existing reels"):
        assert heading in pack, heading
    assert f"`{REELCUT} lint <slug>`" in pack
    assert "No notes yet" in pack and "media/ is empty" in pack and "Nothing logged yet" in pack
    schema = pack.split("## Reel spec JSON schema", 1)[1].split("```json", 1)[1].split("```", 1)[0]
    assert "clips" in json.loads(schema)["properties"]
    assert "| tiktok | 600 s | 2200 |" in pack


def test_pack_with_notes_media_results_and_reels(studio, media):
    (studio / "context/brand.md").write_text("We sell pencils. Keep it playful.\n")
    shutil.copy(media["landscape"], studio / "media/landscape.mp4")
    shutil.copy(media["song"], studio / "media/song.m4a")
    (studio / "media/landscape.mp4.words.json").write_text(json.dumps(
        {"version": 1, "words": [{"text": w, "start": i * 0.3, "end": i * 0.3 + 0.2}
                                 for i, w in enumerate("this pencil writes forever".split())]}))
    folder = studio / "reels/pencil-reel"
    folder.mkdir(parents=True)
    save_spec(folder, ReelSpec(title="Pencil reel", platform="tiktok"), revision=False)
    save_schedule(studio, [ScheduleEntry(slug="pencil-reel", platforms=["tiktok"], when="2026-12-01T19:00", status="posted")])
    for slug, views, hook in (("pencil-reel", 9000, "This pencil never ends"), ("b", 1000, "Meh"), ("c", 800, "")):
        append(studio, LogEntry(slug=slug, platform="tiktok", views=views, date="2026-12-06", hook=hook))
    pack = context.build_pack(studio)
    assert "### context/brand.md" in pack and "We sell pencils" in pack
    assert "| landscape.mp4 | video | 4.0 s |" in pack and "this pencil writes forever" in pack
    assert "| song.m4a | audio |" in pack
    media_section = pack.split("## Media", 1)[1].split("\n## ", 1)[0]
    assert "landscape.mp4.words.json" not in media_section  # sidecars are not listed as media
    assert "9,000 views: This pencil never ends" in pack and "winner" in pack
    assert "| pencil-reel | Pencil reel | tiktok | posted |" in pack


def test_write_pack_and_agents_md(studio):
    path = context.write_pack(studio)
    assert path == studio / ".context/pack.md" and path.read_text().startswith("# Reel Studio context pack")
    wrote = context.ensure_agents_md(studio)
    assert wrote == [studio / "AGENTS.md", studio / "CLAUDE.md"]
    agents_md = (studio / "AGENTS.md").read_text()
    assert REELCUT in agents_md and ".context/pack.md" in agents_md and "never post" in agents_md.lower()
    assert (studio / "CLAUDE.md").read_text() == "@AGENTS.md\n"
    (studio / "AGENTS.md").write_text("mine")
    assert context.ensure_agents_md(studio) == []
    assert (studio / "AGENTS.md").read_text() == "mine"  # the user's edits are kept


def test_context_command(studio, capsys):
    assert main(["context"]) == 0
    assert capsys.readouterr().out.strip() == str(studio / ".context/pack.md")
    assert (studio / "AGENTS.md").is_file()
```

- [ ] **Step 2: Run them to see them fail**

Run: `uv run pytest tests/test_studio_context.py -q`
Expected: FAIL with `ImportError` (no `reelcut.studio.context`).

- [ ] **Step 3: Write the context pack**

Create `reelcut/studio/context.py`:

```python
"""The context pack: everything an AI needs to write a good reel spec, in one markdown file.

`reelcut context` writes .context/pack.md. AGENTS.md (and a CLAUDE.md that imports it) tell
Claude Code and Codex how to work in the workspace; they are written once and then belong to the user.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from ..core import constants as C
from .agents import REELCUT
from .api_media import _file_item as media_item  # the Media page's per-file facts (duration, words)
from .api_media import media_files
from .lint import CAPTION_LIMIT, HASHTAG_LIMIT, MAX_SECONDS, safe_zone
from .performance import latest, load_log, suggest_slots
from .results import median_views, per_post, top_hooks
from .schedule import load_schedule
from .spec import PLATFORMS, ReelSpec, load_spec
from .workspace import atomic_write, reel_dir, slugs

TRANSCRIPT_WORDS = 60

EXAMPLE: dict[str, Any] = {
    "version": 1,
    "title": "Pencil that never ends",
    "platform": "tiktok",
    "fps": 30,
    "clips": [
        {"file": "pencil/closeup.mp4", "start": 1.2, "end": 3.0, "zoom": 1.2, "transition": "dissolve"},
        {"file": "pencil/writing.mp4", "start": 0.0, "end": 4.5, "speed": 1.25},
        {"file": "pencil/photo.jpg", "end": 2.0, "motion": "zoom-in", "volume": 0},
    ],
    "overlays": [{"file": "logo.png", "at": 6.0, "duration": 2.0, "x": 0.8, "y": 0.15, "scale": 0.25}],
    "texts": [{"text": "This pencil never ends", "at": 0.0, "duration": 2.0, "y": 0.22, "size": 110,
               "style": "plain", "entrance": "pop"}],
    "captions": {"source": "words.json", "style": "highlight", "y": None},
    "music": {"file": "music/upbeat.m4a", "start": 12.0, "volume": 0.3, "duck": True},
    "look": None,
    "post": {"caption": "I tested it for a month.", "hashtags": ["#pencil", "#stationery"],
             "first_comment": "Link in bio"},
}

AGENTS_MD = f"""# Reel Studio workspace

You make vertical reels here by writing JSON specs. A deterministic renderer turns each spec into an MP4;
the Reel Studio window previews, schedules and posts them.

## Every time

1. Run `{REELCUT} context` and read `.context/pack.md` fully: the spec schema, allowed values, safe zones,
   the media you can use (with transcripts) and what performed best.
2. Write `reels/<slug>/spec.json` (lowercase slug with dashes). Paths in a spec are relative to `media/`;
   clip times are source seconds, text and overlay times are reel seconds.
3. Run `{REELCUT} lint <slug>` until it reports no errors. Fix warnings unless there is a reason not to.
4. Run `{REELCUT} render <slug> --draft`, then look at frames with `{REELCUT} frame <slug> <seconds>`
   (they land in `reels/<slug>/out/`). Check the hook frame and every text.
5. Tell the user it's ready. The full render (`{REELCUT} render <slug>`) and posting happen in the window.

## Tools

- `{REELCUT} transcribe <slug|media file>`: word timestamps (needed for `captions.source = "words.json"`).
- `{REELCUT} silences <media file>`: silences and keep ranges, for tight cuts.
- `{REELCUT} log <slug> <views> --platform P`: record results when the user gives you numbers.

## Rules

- Never post, schedule or delete posts unless the user asks in this session. Don't edit `settings.json`.
- Don't touch files in `media/`; write only inside `reels/<slug>/`.
- The user's notes in `context/` (brand, voice, what works) beat general advice.
"""


def _notes(root: Path) -> str:
    files = sorted((root / "context").glob("*.md"))
    if not files:
        return "No notes yet. The user can add brand.md, voice.md and what-works.md to context/.\n"
    return "\n".join(f"### context/{p.name}\n\n{p.read_text(encoding='utf-8').strip()}\n" for p in files)


def _values() -> str:
    rows = [("platform", PLATFORMS), ("look", tuple(C.FILTERS)), ("texts[].style", C.TEXT_STYLES),
            ("texts[].entrance", C.ANIMATIONS), ("captions.style", C.CAPTION_STYLES),
            ("clips[].transition", C.TRANSITIONS), ("clips[].motion", C.MOTIONS)]
    return "\n".join(f"- `{name}`: {', '.join(str(v) for v in values)}" for name, values in rows) + "\n"


def _platforms() -> str:
    lines = ["Safe zone = the box (pixels on the 1080x1920 frame) where text stays clear of each app's buttons.",
             "", "| platform | max length | caption + hashtags | hashtags | safe zone left, top, right, bottom |",
             "| --- | --- | --- | --- | --- |"]
    for p in PLATFORMS:
        level_limit = HASHTAG_LIMIT.get(p)
        tags = f"{level_limit[1]} ({level_limit[0]} above)" if level_limit else "no limit"
        lines.append(f"| {p} | {MAX_SECONDS[p]:g} s | {CAPTION_LIMIT[p]} | {tags} | {', '.join(map(str, safe_zone(p)))} |")
    return "\n".join(lines) + "\n"


def _media(root: Path) -> str:
    files = media_files(root)
    if not files:
        return "media/ is empty: ask the user to add clips, music and images.\n"
    lines = ["| file | kind | length | size | words |", "| --- | --- | --- | --- | --- |"]
    transcripts = []
    for p in files:
        item = media_item(root, p)
        length = f"{item['duration']:.1f} s" if item["duration"] else ""
        size = f"{item['width']}x{item['height']}" if item["width"] else ""
        words = item["words"]["count"] if item["words"] else ""
        lines.append(f"| {item['rel']} | {item['kind']} | {length} | {size} | {words} |")
        if item["words"] and item["words"]["count"]:
            preview = " ".join(item["words"]["preview"].split()[:TRANSCRIPT_WORDS])
            transcripts.append(f"- `{item['rel']}`: {preview}")
    out = "\n".join(lines) + "\n"
    if transcripts:
        out += ("\nTranscript starts (full word timings are in `<file>.words.json`, source seconds):\n\n"
                + "\n".join(transcripts) + "\n")
    return out


def _performance(root: Path) -> str:
    posts = latest(load_log(root))
    times, source = suggest_slots(root)
    best = f"Best posting times: {', '.join(times)}{' (from results)' if source == 'performance' else ' (defaults)'}.\n"
    if not posts:
        return "Nothing logged yet.\n\n" + best
    out = ["Top hooks:", ""]
    out += [f"- {h['views']:,} views: {h['hook']} ({h['slug']}, {h['platform']})" for h in top_hooks(posts)]
    med = median_views(posts)
    out += ["", f"Median: {med:,.0f} views." if med is not None else "Verdicts start at 3 logged posts.", ""]
    out += [f"- {r['slug']} on {r['platform']}: {r['views']:,} views" + (f", {r['verdict']}" if r["verdict"] else "")
            for r in per_post(posts)]
    return "\n".join(out) + "\n\n" + best


def _reels(root: Path) -> str:
    names = slugs(root)
    if not names:
        return "No reels yet.\n"
    schedule = load_schedule(root) if (root / "schedule.json").exists() else []
    lines = ["| slug | title | platform | status |", "| --- | --- | --- | --- |"]
    for slug in names:
        try:
            spec = load_spec(reel_dir(root, slug) / "spec.json")
            title, platform = spec.title, spec.platform
        except (OSError, ValueError):
            title, platform = "(broken spec)", ""
        states = {e.status for e in schedule if e.slug == slug}
        status = "posted" if "posted" in states else "scheduled" if states & {"planned", "queued"} else (
            "rendered" if (reel_dir(root, slug) / "out/reel.mp4").is_file() else "draft")
        lines.append(f"| {slug} | {title} | {platform} | {status} |")
    return "\n".join(lines) + "\n"


def build_pack(root: Path) -> str:
    schema = json.dumps(ReelSpec.model_json_schema(), indent=1)
    sections = [
        "# Reel Studio context pack\n\nGenerated by `reelcut context`. Read it all before writing a spec.\n",
        f"## How to work\n\n- Write `reels/<slug>/spec.json`.\n- `{REELCUT} lint <slug>` until there are no errors.\n"
        f"- `{REELCUT} render <slug> --draft`, then `{REELCUT} frame <slug> <seconds>` to look.\n"
        f"- `{REELCUT} transcribe <slug>` before using `captions.source = \"words.json\"`.\n",
        "## Your notes\n\n" + _notes(root),
        f"## Reel spec JSON schema\n\n```json\n{schema}\n```\n",
        f"## Example spec\n\n```json\n{json.dumps(EXAMPLE, indent=2)}\n```\n",
        "## Allowed values\n\n" + _values(),
        "## Platforms: safe zones and limits\n\n" + _platforms(),
        "## Media\n\n" + _media(root),
        "## What performed\n\n" + _performance(root),
        "## Existing reels\n\n" + _reels(root),
    ]
    return "\n".join(sections)


def write_pack(root: Path) -> Path:
    path = root / ".context" / "pack.md"
    atomic_write(path, build_pack(root))
    return path


def ensure_agents_md(root: Path) -> list[Path]:
    wrote = []
    for name, text in (("AGENTS.md", AGENTS_MD), ("CLAUDE.md", "@AGENTS.md\n")):
        path = root / name
        if not path.exists():
            atomic_write(path, text)
            wrote.append(path)
    return wrote
```

The test's `| landscape.mp4 | video | 4.0 s |` row comes from the session `media` fixture (4 s, 1280x720), probed through the cached ffprobe like the Media page.

- [ ] **Step 4: Add the command and write AGENTS.md when the window starts**

In `reelcut/studio/commands.py`, add to the end of `add_parsers`:

```python
    sub.add_parser("context", help="write .context/pack.md (and AGENTS.md/CLAUDE.md if missing) for the AI")
```

Add the handler above `COMMANDS` and register it (`"context": cmd_context`):

```python
def cmd_context(args: argparse.Namespace) -> int:
    from .context import ensure_agents_md, write_pack

    root = workspace.ensure()
    ensure_agents_md(root)
    print(write_pack(root))
    return 0
```

In `reelcut/studio/app.py`, in `serve`, change `workspace.ensure(root)` to:

```python
    workspace.ensure(root)
    from .context import ensure_agents_md

    ensure_agents_md(root)  # agents launched from the window start in the workspace and read it
```

- [ ] **Step 5: Run the tests**

Run: `uv run pytest tests/test_studio_context.py -q`
Expected: all PASS.
Run: `uv run pytest -m "not slow" -q`
Expected: all PASS.

- [ ] **Step 6: Commit**

```bash
git add reelcut/studio/context.py reelcut/studio/commands.py reelcut/studio/app.py tests/test_studio_context.py
git commit -m "Reel Studio: context pack for the AI (schema, media with transcripts, results) and the workspace AGENTS.md" -m "Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```

---

### Task 14: Workflows page (Viral Roblox story, Town story, BlockFrame)

**Files:**
- Create: `reelcut/workflows/__init__.py`, `reelcut/workflows/engine.py`, `reelcut/workflows/blockframe.py`
- Create: `reelcut/workflows/viral.toml`, `reelcut/workflows/viral.txt`, `reelcut/workflows/town.toml`, `reelcut/workflows/town.txt`, `reelcut/workflows/blockframe.toml`
- Create (copied, never typed out): `reelcut/workflows/blockframe/prompts/*`, `reelcut/workflows/blockframe/cast/*.md`, `reelcut/workflows/blockframe/worlds/*.md`
- Create: `reelcut/studio/api_workflows.py`, `reelcut/studio/ui/workflows.js`
- Modify: `reelcut/studio/app.py` (`PAGE_MODULES`), `reelcut/studio/ui/index.html` (script tag)
- Test: `tests/test_workflows.py`, `tests/js/run_workflow.mjs`, `tests/test_studio_workflows.py`

**Interfaces:**
- Consumes: `routes`, `agents.available/launch`. Reads (never modifies) `/home/jp/reelcut/src/ViralRobloxWorkflow.js`, `TownWorkflow.js`, `BlockFrameWorkflow.js` for the parity tests.
- Produces:
  - `engine.WorkflowError(ValueError)`, `engine.Option(id, label, text)`, `engine.Field(id, label, kind, default, placeholder, options, min, max)`, `engine.Workflow(id, title, description, fields, template, computed, builder, order)` with `field(id)` and `as_dict()` (options without their text), `engine.load(path)`, `engine.load_all(folder) -> list[Workflow]` (by `order`, then id), `engine.values(wf, raw)`, `engine.number(field, raw)`, `engine.pick(options, id)`, `engine.ids(raw)`, `engine.clean(value)`, `engine.evaluate(expr, scope)`, `engine.js_round(x)`, `engine.js_str(value)`, `engine.parse(template)`, `engine.fill(wf, raw) -> str`.
  - `blockframe.DEFAULT_DIR` (= `reelcut/workflows/blockframe/`), `blockframe.SOURCE_DIR`, `blockframe.reader(folder) -> Reader`, `blockframe.fix_options(read) -> list[Option]`, `blockframe.missing_notice(rel)`, `blockframe.word_range(seconds)`, `blockframe.build(wf, raw, read=None) -> str`.
  - `api_workflows.FOLDER`, `api_workflows.cards() -> dict[str, Workflow]`, `api_workflows.fill(card, values) -> str`.
  - Routes: `GET /api/workflows` → `{workflows: [as_dict, BlockFrame's fixes options filled from fixes.txt], agents}`; `POST /api/workflows/render {id, values}` → `{prompt}`; `POST /api/workflows/run {id, values, agent}` → opens the agent in a terminal in the workspace with the filled prompt.
  - `PAGE_MODULES = ("api_reels", "api_media", "api_schedule", "api_results", "api_workflows")`.

Template syntax (documented in `engine.py`): `{{name}}`, `{{name.text}}` / `{{name.label}}` for a select's chosen option, `{{#if name}}…{{else}}…{{/if}}`, `{{#eq name "id"}}…{{else}}…{{/eq}}`, and `[computed]` arithmetic with `round()` that rounds halves up like JavaScript's `Math.round`. The Viral and Town templates below are the old app's prompt texts (the user's own), converted to this syntax and checked byte-for-byte against the original JS with node (`tests/test_workflows.py`). Each file below ends with a single newline; `engine.load` drops it, because the prompts have none.

- [ ] **Step 1: Copy the BlockFrame course files into the package**

The BlockFrame prompt texts are the user's purchased course material. They go into the repo by copying, never by retyping them or pasting them anywhere else, and that is acceptable only because `JPCodes44/reelcut-py` is a private repo. First confirm it is still private:

```bash
gh repo view JPCodes44/reelcut-py --json visibility -q .visibility
```

Expected: `PRIVATE`. If it prints anything else, stop: don't copy or commit the files, and report back.

Then copy:

```bash
mkdir -p reelcut/workflows/blockframe
cp -r ~/.claude/skills/blockframe-video/prompts ~/.claude/skills/blockframe-video/cast ~/.claude/skills/blockframe-video/worlds reelcut/workflows/blockframe/
ls reelcut/workflows/blockframe/prompts reelcut/workflows/blockframe/cast reelcut/workflows/blockframe/worlds
```

Expected: `prompts/` holds fixes.txt, fix-scene.md, make-video.md, master-prompt.md, production-template.txt, publish.md, setup-test.md, story-ideas.md, thumbnail.md, voice-design.md, voiceover-script.md; `cast/` holds explorer, jake, mia, robot, tycoon, zombie (.md); `worlds/` holds candyland, city, lava-island, moon-base, pirate-cove, sky-islands, street, underwater-city (.md). Don't copy `SKILL.md` or `reference/`. Don't open or quote these files in commit messages, test names or logs.

- [ ] **Step 2: Write the failing tests**

Create `tests/js/run_workflow.mjs` (it runs one function of the old app's read-only JS in a sandbox, for parity):

```js
// node run_workflow.mjs <file.js> <function> <json input> [blockframe folder]: runs one old-app workflow function.
import fs from "fs"; import vm from "vm"; import path from "path";
const [file, fn, input, folder] = process.argv.slice(2);
const src = fs.readFileSync(file, "utf8").replace(".pragma library", "");
const ctx = {}; vm.createContext(ctx); vm.runInContext(src, ctx);
const read = (rel) => { try { return fs.readFileSync(path.join(folder || "/nonexistent", rel), "utf8"); } catch { return ""; } };
process.stdout.write(ctx[fn](JSON.parse(input), read));
```

Create `tests/test_workflows.py` (the BlockFrame tests use a made-up stand-in folder; the parity tests skip when node or the old app's files are missing):

```python
import json
import shutil
import subprocess
from pathlib import Path

import pytest

from reelcut.workflows import blockframe, engine
from reelcut.workflows.engine import Field, Option, Workflow, WorkflowError

FOLDER = Path(engine.__file__).parent
OLD_APP = Path("/home/jp/reelcut/src")  # read only: the original cards, for byte-for-byte parity
RUNNER = Path(__file__).parent / "js/run_workflow.mjs"
NODE = shutil.which("node")


def wf(template, fields=(), computed=None):
    return Workflow(id="t", title="T", description="", fields=tuple(fields), template=template,
                    computed=computed or {})


def test_the_three_cards_load_in_order():
    cards = engine.load_all(FOLDER)
    assert [c.id for c in cards] == ["viral", "town", "blockframe"]
    viral = cards[0]
    assert viral.builder == "template" and not viral.template.endswith("\n")
    assert viral.computed == {"words": "round(length * 4.2)", "fps_ratio": "round(fps / 24 * 10) / 10"}
    assert cards[2].builder == "blockframe"
    for card in cards[:2]:
        assert engine.fill(card, {}).strip()  # defaults fill without errors


def test_variables_and_blocks():
    color = Field("color", "Color", "select", default="r",
                  options=(Option("r", "Red", "warm"), Option("", "None", "")))
    t = wf('{{name}}|{{color}}|{{color.text}}|{{#if name}}yes{{else}}no{{/if}}|{{#eq color "r"}}R{{/eq}}'
           '{{#if color}}C{{else}}-{{/if}}', [Field("name", "Name"), color])
    assert engine.fill(t, {"name": "  Ann  "}) == "Ann|Red|warm|yes|RC"
    assert engine.fill(t, {"name": "", "color": ""}) == "|None||no|-"
    assert engine.fill(t, {"color": "nope"}) == "|Red|warm|no|RC"  # unknown option: the first one


def test_numbers_follow_parse_int_and_fall_back():
    f = Field("n", "N", "number", default=60, min=15, max=180)
    assert [engine.number(f, x) for x in ("90", " 45s", "abc", "500", "", None, 30.9)] == [90, 45, 60, 60, 60, 60, 30]


def test_computed_values_round_like_javascript():
    t = wf("{{words}} {{ratio}}", [Field("length", "L", "number", default=60), Field("fps", "F", "number", default=30)],
           {"words": "round(length * 4.2)", "ratio": "round(fps / 24 * 10) / 10"})
    assert engine.fill(t, {}) == "252 1.3"
    assert engine.fill(t, {"length": "15", "fps": "24"}) == "63 1"
    assert engine.js_round(2.5) == 3 and engine.js_round(-2.5) == -2
    for bad in ("__import__('os')", "length ** 2", "fps / 0", "nope + 1", "round(1, 2)"):
        with pytest.raises(WorkflowError):
            engine.evaluate(bad, {"length": 1, "fps": 0})


def test_multi_values():
    t = wf("{{tags}}", [Field("tags", "Tags", "multi")])
    assert engine.fill(t, {"tags": ["a", " b ", ""]}) == "a,b"
    assert engine.fill(t, {"tags": "a, b"}) == "a,b"


@pytest.mark.parametrize("template,match", [
    ("{{#if x}}open", "never closed"), ("{{else}}", "without an open block"), ("{{/if}}", "doesn't close"),
    ("{{#eq x}}a{{/eq}}", "needs a quoted value"), ("{{x y}}", "unknown template tag"),
])
def test_template_errors(template, match):
    with pytest.raises(WorkflowError, match=match):
        engine.parse(template)


def test_unknown_names_and_bad_attributes():
    with pytest.raises(WorkflowError, match="not a field"):
        engine.fill(wf("{{missing}}"), {})
    with pytest.raises(WorkflowError, match="not a select field"):
        engine.fill(wf("{{name.text}}", [Field("name", "Name")]), {})


def test_bad_definitions(tmp_path):
    (tmp_path / "a.toml").write_text('id = "a"\ntitle = "A"\n[[fields]]\nid = "x"\nkind = "dropdown"\n')
    with pytest.raises(WorkflowError, match="kind must be one of"):
        engine.load(tmp_path / "a.toml")
    (tmp_path / "a.toml").write_text('id = "a"\ntitle = "A"\n[[fields]]\nid = "x"\nkind = "select"\n')
    with pytest.raises(WorkflowError, match="a select needs options"):
        engine.load(tmp_path / "a.toml")
    (tmp_path / "a.toml").write_text('id = "a"\ntitle = "A"\ntemplate = "a.txt"\n')
    (tmp_path / "a.txt").write_text("{{#if x}}\n")
    with pytest.raises(WorkflowError, match="never closed"):
        engine.load(tmp_path / "a.toml")
    (tmp_path / "a.toml").write_text('title = "no id"\n')
    with pytest.raises(WorkflowError, match="a.toml"):
        engine.load(tmp_path / "a.toml")


def test_a_new_card_needs_no_code(tmp_path):
    (tmp_path / "hello.toml").write_text('id = "hello"\ntitle = "Hello"\ntemplate = "hello.txt"\n'
                                         '[[fields]]\nid = "who"\nlabel = "Who"\ndefault = "world"\n')
    (tmp_path / "hello.txt").write_text("Hello, {{who}}!\n")
    (card,) = engine.load_all(tmp_path)
    assert engine.fill(card, {}) == "Hello, world!"
    assert card.as_dict()["fields"][0] == {"id": "who", "label": "Who", "kind": "text", "default": "world",
                                           "placeholder": "", "min": None, "max": None, "options": []}


def run_js(file, fn, values, folder=None):
    args = [NODE, str(RUNNER), str(OLD_APP / file), fn, json.dumps(values)] + ([str(folder)] if folder else [])
    return subprocess.run(args, capture_output=True, text=True, check=True, timeout=30).stdout


needs_old_app = pytest.mark.skipif(not NODE or not (OLD_APP / "ViralRobloxWorkflow.js").is_file(),
                                   reason="needs node and the old app's workflow JS")

VIRAL_CASES = [
    {},
    {"fps": "30", "length": "90", "voice": "rant", "plug": "textink", "storyType": "comedy", "endingType": "open",
     "rule": "In this world, words are money.", "cast": "Finn", "stakes": "midnight", "motif": "blinks",
     "ending": "last line", "avoid": "violence", "extra": "SCRIPT\nline 2", "narrator": "third"},
    {"fps": "abc", "length": "500", "plug": "custom", "plugText": "my app"},
    {"fps": "24", "length": "45s", "plug": "custom", "narrator": "nope", "storyType": "justice"},
]


@needs_old_app
@pytest.mark.parametrize("values", VIRAL_CASES)
def test_viral_matches_the_old_app(values):
    card = {c.id: c for c in engine.load_all(FOLDER)}["viral"]
    assert engine.fill(card, values) == run_js("ViralRobloxWorkflow.js", "viralPrompt", values)


@needs_old_app
@pytest.mark.parametrize("values", [{}, {"story": "  A story\nwith lines  "}])
def test_town_matches_the_old_app(values):
    card = {c.id: c for c in engine.load_all(FOLDER)}["town"]
    assert engine.fill(card, values) == run_js("TownWorkflow.js", "townPrompt", values)


@pytest.fixture
def fake_course(tmp_path):
    """Made-up stand-ins for the course files (the real text is never used in tests)."""
    body = ("Make {{IDEA}} in {{KIT}}.\nHook: {{HOOK}}\nGenre {{GENRE}} cast {{CAST}}\n{{CAST_DESIGNS}}\n"
            "World {{WORLD}}\n{{WORLD_DESIGN}}\n\n\n\nLen {{LENGTH}} words {{WORDS}} narr {{NARRATOR}} end {{ENDING}} "
            "mp3 {{MP3}}\n{{SCRIPT}}\nPrefs {{PREFERENCES}}\nFix {{FIXES}}\n{{TEMPLATE}}\n{{EXTRA}} {{UNKNOWN}}\n")
    files = {"prompts/make-video.md": body, "prompts/fix-scene.md": body, "prompts/production-template.txt": "TEMPLATE BODY\n",
             "prompts/fixes.txt": "a|Arms|Fix the arms.\nb|Light|Fix | the light.\nbad line\n",
             "cast/jake.md": "Jake design\n", "cast/mia.md": "Mia design\n", "worlds/candyland.md": "Candy world\n"}
    for rel, text in files.items():
        (tmp_path / rel).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / rel).write_text(text)
    return tmp_path


def blockframe_card():
    return {c.id: c for c in engine.load_all(FOLDER)}["blockframe"]


FULL = {"which": "fix", "fixes": "b,a", "cast": "jake,mia,robot", "otherCast": "Grandpa", "world": "candyland",
        "genre": "comedy", "length": "90", "narrator": "second", "ending": "cliffhanger", "mp3": "/x.mp3",
        "script": "First line\nsecond", "idea": "an idea", "extra": "more"}


def test_blockframe_fills_the_course_file(fake_course):
    text = blockframe.build(blockframe_card(), FULL, blockframe.reader(fake_course))
    assert text.startswith("Make an idea in ~/tools/BlockFrame_Starter_Kit.\nHook: First line\n")
    assert "Genre Comedy cast Jake, Mia, Robot Buddy, Grandpa\n  - Jake design\n  - Mia design\nWorld Candyland\n  Candy world" in text
    assert "Len 90 words 203–225 narr second person" in text and "mp3 /x.mp3" in text
    assert "Prefs genre: Comedy; characters: Jake, Mia, Robot Buddy, Grandpa; world: Candyland; starting point: an idea; more" in text
    assert "Fix - Fix the arms.\n- Fix | the light.\nTEMPLATE BODY" in text
    assert "{{UNKNOWN}}" in text and "\n\n\n" not in text


def test_blockframe_defaults_and_fix_options(fake_course):
    read = blockframe.reader(fake_course)
    text = blockframe.build(blockframe_card(), {"length": "9999"}, read)  # the default step: make the video
    assert "Len 120 words 270–300" in text and "Prefs none, surprise me" in text
    assert [(o.id, o.label) for o in blockframe.fix_options(read)] == [("a", "Arms"), ("b", "Light")]
    assert read("../outside.txt") == ""


def test_blockframe_missing_file_notice(tmp_path):
    text = blockframe.build(blockframe_card(), {"which": "ideas"}, blockframe.reader(tmp_path))
    assert text.startswith("BlockFrame prompt file blockframe/prompts/story-ideas.md is missing")


@needs_old_app
@pytest.mark.parametrize("values", [{"which": "video"}, FULL, {"length": "9999", "world": "city", "which": "video"}])
def test_blockframe_matches_the_old_app(fake_course, values):
    want = run_js("BlockFrameWorkflow.js", "blockframePrompt", values, fake_course)
    assert blockframe.build(blockframe_card(), values, blockframe.reader(fake_course)) == want


def test_the_course_files_are_in_the_package():
    """Task 14 copies them from ~/.claude/skills/blockframe-video/ (private repo only)."""
    card = blockframe_card()
    for option in card.field("which").options:
        assert (blockframe.DEFAULT_DIR / option.text).is_file(), option.text
    for option in card.field("cast").options:
        assert (blockframe.DEFAULT_DIR / f"cast/{option.id}.md").is_file(), option.id
    for option in card.field("world").options:
        if option.id:
            assert (blockframe.DEFAULT_DIR / f"worlds/{option.id}.md").is_file(), option.id
    assert blockframe.fix_options(blockframe.reader(blockframe.DEFAULT_DIR))
    assert not blockframe.build(card, {}).startswith("BlockFrame prompt file")
```

Create `tests/test_studio_workflows.py`:

```python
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
```

- [ ] **Step 3: Run them to see them fail**

Run: `uv run pytest tests/test_workflows.py tests/test_studio_workflows.py -q`
Expected: FAIL with `ModuleNotFoundError: No module named 'reelcut.workflows'`.

- [ ] **Step 4: Write the template engine**

Create `reelcut/workflows/__init__.py`:

```python
"""Workflow prompt cards for the Workflows page: TOML definitions plus templates in this folder."""
```

Create `reelcut/workflows/engine.py`:

```python
"""Workflow prompt cards: a TOML definition (the card's fields) plus a template, filled live.

Template syntax, deliberately tiny:
  {{name}}                            the field's value (text trimmed; numbers printed like JavaScript)
  {{name.text}} / {{name.label}}      an attribute of the chosen option of a select field
  {{#if name}}A{{else}}B{{/if}}       A when the value is non-empty (a select: its option id is non-empty)
  {{#eq name "id"}}A{{else}}B{{/eq}}  A when the value (a select: its option id) equals "id"
Blocks nest; {{else}} is optional. [computed] entries are arithmetic over number fields:
numbers, names, + - * / ( ) and round() (JavaScript's Math.round: halves go up).
"""

from __future__ import annotations

import ast
import math
import re
import tomllib
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any


class WorkflowError(ValueError):
    pass


@dataclass(frozen=True)
class Option:
    id: str
    label: str
    text: str = ""


@dataclass(frozen=True)
class Field:
    id: str
    label: str
    kind: str = "text"  # text | textarea | select | multi | number
    default: Any = ""
    placeholder: str = ""
    options: tuple[Option, ...] = ()
    min: float | None = None
    max: float | None = None


@dataclass(frozen=True)
class Workflow:
    id: str
    title: str
    description: str
    fields: tuple[Field, ...]
    template: str = ""
    computed: dict[str, str] = field(default_factory=dict)
    builder: str = "template"  # "template", or the name of a Python builder (blockframe)
    order: int = 100

    def field(self, field_id: str) -> Field:
        for f in self.fields:
            if f.id == field_id:
                return f
        raise WorkflowError(f"{self.id} has no field {field_id!r}")

    def as_dict(self) -> dict[str, Any]:
        return {
            "id": self.id, "title": self.title, "description": self.description, "builder": self.builder,
            "fields": [{"id": f.id, "label": f.label, "kind": f.kind, "default": f.default,
                        "placeholder": f.placeholder, "min": f.min, "max": f.max,
                        "options": [{"id": o.id, "label": o.label} for o in f.options]} for f in self.fields],
        }


KINDS = ("text", "textarea", "select", "multi", "number")


def _field(data: dict[str, Any], where: str) -> Field:
    kind = data.get("kind", "text")
    if kind not in KINDS:
        raise WorkflowError(f"{where}: kind must be one of {', '.join(KINDS)}")
    options = tuple(Option(str(o["id"]), str(o["label"]), str(o.get("text", ""))) for o in data.get("options", []))
    if kind == "select" and not options:
        raise WorkflowError(f"{where}: a select needs options")
    return Field(id=str(data["id"]), label=str(data.get("label", data["id"])), kind=kind,
                 default=data.get("default", ""), placeholder=str(data.get("placeholder", "")), options=options,
                 min=data.get("min"), max=data.get("max"))


def load(path: Path) -> Workflow:
    try:
        data = tomllib.loads(path.read_text(encoding="utf-8"))
        fields = tuple(_field(f, f"{path.name} field {i}") for i, f in enumerate(data.get("fields", [])))
        template = ""
        if data.get("template"):
            template = (path.parent / data["template"]).read_text(encoding="utf-8")
            template = template[:-1] if template.endswith("\n") else template  # editors add one; the prompt has none
        wf = Workflow(id=str(data["id"]), title=str(data["title"]), description=str(data.get("description", "")),
                      fields=fields, template=template, computed=dict(data.get("computed", {})),
                      builder=str(data.get("builder", "template")), order=int(data.get("order", 100)))
    except (OSError, KeyError, TypeError, ValueError, tomllib.TOMLDecodeError) as e:
        raise WorkflowError(f"{path.name}: {e}") from None
    if wf.builder == "template":
        parse(wf.template)  # a broken template fails at load, not when the card is used
    return wf


def load_all(folder: Path) -> list[Workflow]:
    return sorted((load(p) for p in sorted(folder.glob("*.toml"))), key=lambda w: (w.order, w.id))


# ── values ──

_INT = re.compile(r"^\s*([+-]?\d+)")


def clean(value: Any) -> str:
    return "" if value is None else str(value).strip()


def pick(options: tuple[Option, ...], option_id: str) -> Option:
    """The option with this id, else the first one (like the old app's pick())."""
    for o in options:
        if o.id == option_id:
            return o
    return options[0]


def number(f: Field, raw: Any) -> int:
    """parseInt semantics: leading digits count; anything out of [min, max] falls back to the default."""
    m = _INT.match(clean(raw))
    if m:
        n = int(m.group(1))
        if (f.min is None or n >= f.min) and (f.max is None or n <= f.max):
            return n
    return int(f.default)


def ids(raw: Any) -> list[str]:
    items = raw if isinstance(raw, list) else clean(raw).split(",")
    return [s for s in (clean(x) for x in items) if s]


def values(wf: Workflow, raw: dict[str, Any]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for f in wf.fields:
        given = raw.get(f.id, f.default)
        if f.kind == "number":
            out[f.id] = number(f, given)
        elif f.kind == "select":
            out[f.id] = pick(f.options, clean(given))
        elif f.kind == "multi":
            out[f.id] = ids(given)
        else:
            out[f.id] = clean(given)
    for name, expr in wf.computed.items():
        out[name] = evaluate(expr, out)
    return out


# ── computed numbers ──


def js_round(x: float) -> int:
    return math.floor(x + 0.5)


def evaluate(expr: str, scope: dict[str, Any]) -> float:
    def ev(node: ast.AST) -> float:
        if isinstance(node, ast.Expression):
            return ev(node.body)
        if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)) and not isinstance(node.value, bool):
            return node.value
        if isinstance(node, ast.Name):
            value = scope.get(node.id)
            if isinstance(value, bool) or not isinstance(value, (int, float)):
                raise WorkflowError(f"{expr!r}: {node.id} is not a number field")
            return value
        if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.USub):
            return -ev(node.operand)
        if isinstance(node, ast.BinOp) and isinstance(node.op, (ast.Add, ast.Sub, ast.Mult, ast.Div)):
            a, b = ev(node.left), ev(node.right)
            if isinstance(node.op, ast.Add):
                return a + b
            if isinstance(node.op, ast.Sub):
                return a - b
            if isinstance(node.op, ast.Mult):
                return a * b
            if b == 0:
                raise WorkflowError(f"{expr!r}: division by zero")
            return a / b
        if (isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == "round"
                and len(node.args) == 1 and not node.keywords):
            return js_round(ev(node.args[0]))
        raise WorkflowError(f"{expr!r}: only numbers, number fields, + - * / and round() are allowed")

    try:
        tree = ast.parse(expr, mode="eval")
    except SyntaxError as e:
        raise WorkflowError(f"{expr!r}: {e.msg}") from None
    return ev(tree)


def js_str(value: Any) -> str:
    """How JavaScript prints a value: 60 not 60.0, 2.5 as 2.5."""
    if isinstance(value, Option):
        return value.label
    if isinstance(value, list):
        return ",".join(value)
    if isinstance(value, float):
        return str(int(value)) if value.is_integer() else repr(value)
    return str(value)


# ── templates ──

_TAG = re.compile(r"\{\{(.*?)\}\}", re.DOTALL)
_OPEN = re.compile(r'^#(if|eq)\s+([A-Za-z_][\w.]*)(?:\s+"([^"]*)")?$')
_VAR = re.compile(r"^([A-Za-z_]\w*)(?:\.(id|label|text))?$")


@dataclass
class _Block:
    kind: str  # "if" | "eq"
    name: str
    arg: str | None
    yes: list[Any] = field(default_factory=list)
    no: list[Any] = field(default_factory=list)


def parse(template: str) -> list[Any]:
    """Text and {{name}} tags become a list of str / ("var", name, attr) / _Block."""
    root: list[Any] = []
    stack: list[tuple[_Block, bool]] = []  # (block, in_else)

    def target() -> list[Any]:
        if not stack:
            return root
        block, in_else = stack[-1]
        return block.no if in_else else block.yes

    pos = 0
    for m in _TAG.finditer(template):
        if m.start() > pos:
            target().append(template[pos:m.start()])
        pos = m.end()
        tag = m.group(1).strip()
        opened = _OPEN.match(tag)
        if opened:
            kind, name, arg = opened.groups()
            if kind == "eq" and arg is None:
                raise WorkflowError(f'{{{{#eq {name}}}}} needs a quoted value, like {{{{#eq {name} "id"}}}}')
            block = _Block(kind, name, arg)
            target().append(block)
            stack.append((block, False))
        elif tag == "else":
            if not stack or stack[-1][1]:
                raise WorkflowError("{{else}} without an open block")
            stack[-1] = (stack[-1][0], True)
        elif tag in ("/if", "/eq"):
            if not stack or stack[-1][0].kind != tag[1:]:
                raise WorkflowError(f"{{{{{tag}}}}} doesn't close the open block")
            stack.pop()
        elif _VAR.match(tag):
            name, attr = _VAR.match(tag).groups()
            target().append(("var", name, attr))
        else:
            raise WorkflowError(f"unknown template tag {{{{{tag}}}}}")
    if pos < len(template):
        target().append(template[pos:])
    if stack:
        raise WorkflowError(f"{{{{#{stack[-1][0].kind} {stack[-1][0].name}}}}} is never closed")
    return root


def _lookup(scope: dict[str, Any], name: str) -> Any:
    if name not in scope:
        raise WorkflowError(f"the template uses {name!r}, which is not a field")
    return scope[name]


def _render(nodes: list[Any], scope: dict[str, Any]) -> str:
    out: list[str] = []
    for node in nodes:
        if isinstance(node, str):
            out.append(node)
        elif isinstance(node, tuple):
            _, name, attr = node
            value = _lookup(scope, name)
            if attr:
                if not isinstance(value, Option):
                    raise WorkflowError(f"{name}.{attr}: {name} is not a select field")
                out.append(getattr(value, attr))
            else:
                out.append(js_str(value))
        else:
            value = _lookup(scope, node.name)
            key = value.id if isinstance(value, Option) else value
            hit = bool(key) if node.kind == "if" else js_str(key) == node.arg
            out.append(_render(node.yes if hit else node.no, scope))
    return "".join(out)


def fill(wf: Workflow, raw: dict[str, Any]) -> str:
    return _render(parse(wf.template), values(wf, raw))
```

- [ ] **Step 5: Write the BlockFrame builder**

Create `reelcut/workflows/blockframe.py`:

```python
"""The BlockFrame card: fills the course's own prompt files. A port of fillPrompt in the old app's
BlockFrameWorkflow.js.

The prompt texts are the user's purchased BlockFrame Academy material, copied into blockframe/
next to this file (prompts/*.md, prompts/fixes.txt, prompts/production-template.txt, cast/<id>.md,
worlds/<id>.md) from ~/.claude/skills/blockframe-video/. That is acceptable only because the
JPCodes44/reelcut-py repo is private: keep it private.
"""

from __future__ import annotations

import math
import re
from collections.abc import Callable
from pathlib import Path
from typing import Any

from .engine import Option, Workflow, clean, ids, number, pick

KIT = "~/tools/BlockFrame_Starter_Kit"
DEFAULT_DIR = Path(__file__).resolve().parent / "blockframe"
SOURCE_DIR = "~/.claude/skills/blockframe-video"
Reader = Callable[[str], str]


def reader(folder: str | Path) -> Reader:
    """read(relative path) -> the file's text, or "" when it is missing or outside the folder."""
    base = Path(folder).expanduser().resolve()

    def read(rel: str) -> str:
        target = (base / rel).resolve()
        if base not in target.parents:
            return ""
        try:
            return target.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            return ""

    return read


def fix_options(read: Reader) -> list[Option]:
    """prompts/fixes.txt, one per line: id|label|sentence to send."""
    out = []
    for line in clean(read("prompts/fixes.txt")).split("\n"):
        parts = line.split("|")
        if len(parts) >= 3:
            out.append(Option(clean(parts[0]), clean(parts[1]), clean("|".join(parts[2:]))))
    return out


def missing_notice(rel: str) -> str:
    return (f"BlockFrame prompt file blockframe/{rel} is missing from Reel Studio.\n\n"
            f"Copy the course files in again: {SOURCE_DIR}/prompts, cast and worlds go into "
            "reelcut/workflows/blockframe/ in the reelcut-py repo (a private repo).")


def js_round(x: float) -> int:
    return math.floor(x + 0.5)


def word_range(seconds: int) -> str:
    # Spoken at ~135-150 words a minute: 120 s -> 270-300 words, the course's number.
    return f"{js_round(seconds * 2.25)}–{js_round(seconds * 2.5)}"


def build(wf: Workflow, raw: dict[str, Any], read: Reader | None = None) -> str:
    read = read or reader(DEFAULT_DIR)
    which = pick(wf.field("which").options, clean(raw.get("which", wf.field("which").default)))
    rel = which.text  # the step's file, relative to the blockframe folder
    body = read(rel)
    if not clean(body):
        return missing_notice(rel)

    seconds = number(wf.field("length"), raw.get("length", wf.field("length").default))
    genre = pick(wf.field("genre").options, clean(raw.get("genre", "")))
    world = pick(wf.field("world").options, clean(raw.get("world", "")))
    narrator = pick(wf.field("narrator").options, clean(raw.get("narrator", wf.field("narrator").default)))
    ending = pick(wf.field("ending").options, clean(raw.get("ending", wf.field("ending").default)))
    cast_ids = ids(raw.get("cast", ""))
    cast_labels = {o.id: o.label for o in wf.field("cast").options}
    names = [cast_labels[i] for i in cast_ids if i in cast_labels]
    other = clean(raw.get("otherCast", ""))
    if other:
        names.append(other)
    script = clean(raw.get("script", ""))
    idea = clean(raw.get("idea", ""))
    extra = clean(raw.get("extra", ""))

    designs = "\n".join("  - " + s for s in (clean(read(f"cast/{i}.md")) for i in cast_ids) if s)
    world_design = clean(read(f"worlds/{world.id}.md")) if world.id else ""
    chosen = ids(raw.get("fixes", ""))
    fixes = "\n".join("- " + f.text for f in fix_options(read) if f.id in chosen)

    prefs = []
    if genre.id:
        prefs.append("genre: " + genre.label)
    if names:
        prefs.append("characters: " + ", ".join(names))
    if world.id:
        prefs.append("world: " + world.label)
    if idea:
        prefs.append("starting point: " + idea)
    if extra:
        prefs.append(extra)

    fields = {
        "KIT": KIT,
        "IDEA": idea or "[paste the hook, premise and twist of your idea]",
        "HOOK": script.split("\n")[0] if script else (idea or "[the first line of your video]"),
        "GENRE": genre.label if genre.id else "[suspense / funny / emotional]",
        "CAST": ", ".join(names) if names else "[main character's name]",
        "CAST_DESIGNS": designs,
        "WORLD": world.label if world.id else "[where it happens]",
        "WORLD_DESIGN": "  " + world_design if world_design else "",
        "LENGTH": str(seconds),
        "WORDS": word_range(seconds),
        "NARRATOR": narrator.text,
        "ENDING": ending.text,
        "MP3": clean(raw.get("mp3", "")) or "none yet",
        "SCRIPT": script or "[paste your complete voiceover script here]",
        "PREFERENCES": "; ".join(prefs) if prefs else "none, surprise me",
        "FIXES": fixes or "[say what's wrong, scene by scene]",
        "TEMPLATE": clean(read("prompts/production-template.txt")),
        "EXTRA": extra,
    }
    text = re.sub(r"\{\{([A-Z_0-9]+)\}\}", lambda m: fields.get(m.group(1), m.group(0)), body)
    return re.sub(r"\n{3,}", "\n\n", text).strip()
```

- [ ] **Step 6: Write the three cards**

Create `reelcut/workflows/viral.toml`:

```toml
id = "viral"
title = "Viral Roblox story"
order = 1
template = "viral.txt"
description = "One prompt for a fresh Claude session, built from ten viral references: \"In this world\" hook, a cut every second, a fast high-pitched narrator, flat drawn faces, slow push-ins, cinematic light, one-word captions. Made in the Town Story Engine, checked against the measured numbers and by Gemini. It pitches what you leave blank, shows you the script before voicing and never posts unless you say so."

[computed]
words = "round(length * 4.2)"
fps_ratio = "round(fps / 24 * 10) / 10"

[[fields]]
id = "rule"
label = "Rule"
kind = "text"
placeholder = "Rule: In this world, ... (blank: Claude pitches three)"

[[fields]]
id = "storyType"
label = "Story"
kind = "select"
default = ""

[[fields.options]]
id = ""
label = "Let Claude pitch"

[[fields.options]]
id = "heartfelt"
label = "Heartfelt loophole"
text = "Heartfelt loophole: a kid on the losing end of the rule, someone they love about to be lost, a loophole found in the rules themselves, a quiet win that costs something. Model: the \"one word\" reference (\"I just made sure mine was long enough\")."

[[fields.options]]
id = "comedy"
label = "Comedy chaos"
text = "Comedy chaos: the rule causes escalating disasters, a gag every 2-3 seconds, the narrator keeps making it worse, ends on the biggest gag as a callback to the opening."

[[fields.options]]
id = "underdog"
label = "Underdog vs villain"
text = "Underdog vs villain: a villain with a face (troll, giant, mayor, monster teacher) uses the rule against me; helpers fail one by one; a ticking counter; I win in an action climax with the loophole."

[[fields.options]]
id = "mystery"
label = "Mystery twist"
text = "Mystery twist: something about the rule doesn't add up; clues planted early in the gag list; the reveal at ~75% reframes the opening line."

[[fields.options]]
id = "justice"
label = "Karma / justice"
text = "Karma: a bully or cheater abuses the rule; the rule turns on them in the most fitting, visual way; satisfying last-line payoff."

[[fields]]
id = "length"
label = "Length (s)"
kind = "number"
default = 60
min = 15
max = 180

[[fields]]
id = "narrator"
label = "Narrator"
kind = "select"
default = "kid"

[[fields.options]]
id = "kid"
label = "First person kid"
text = "First person, a kid narrator who says their age early (\"I'm 11\")."

[[fields.options]]
id = "teen"
label = "First person teen"
text = "First person, a teenager (high school or university)."

[[fields.options]]
id = "third"
label = "Third person"
text = "Third person, about one lead character (\"Leo\")."

[[fields]]
id = "voice"
label = "Voice"
kind = "select"
default = "callan"

[[fields.options]]
id = "callan"
label = "Callan (Higgsfield, matches the references)"

[[fields.options]]
id = "rant"
label = "roblox rant (Fish, free)"

[[fields]]
id = "plug"
label = "Plug"
kind = "select"
default = "none"

[[fields.options]]
id = "none"
label = "No plug (pure story)"

[[fields.options]]
id = "textink"
label = "TextInk beat"

[[fields.options]]
id = "custom"
label = "Custom plug"

[[fields]]
id = "fps"
label = "fps"
kind = "number"
default = 60
min = 1
max = 120
placeholder = "60"

[[fields]]
id = "plugText"
label = "Custom plug"
kind = "text"
placeholder = "What to plug, and the line or link it ends on"

[[fields]]
id = "cast"
label = "Cast and places"
kind = "text"
placeholder = "Cast and places (optional): best friend Finn across the street, the dock..."

[[fields]]
id = "stakes"
label = "Stakes / deadline"
kind = "text"
placeholder = "Stakes / deadline (optional): Finn's boat leaves tomorrow"

[[fields]]
id = "motif"
label = "Callback motif"
kind = "text"
placeholder = "Callback motif (optional): three flashlight blinks"

[[fields]]
id = "endingType"
label = "Ending"
kind = "select"
default = ""

[[fields.options]]
id = ""
label = "Let Claude pick"

[[fields.options]]
id = "closed"
label = "Closed twist"
text = "a closed twist: the last line recasts line 1 and the story is done."

[[fields.options]]
id = "open"
label = "Open question"
text = "an open question or cliffhanger that makes people comment (\"what would your word be?\"), after the story's own payoff, never instead of it."

[[fields]]
id = "ending"
label = "Ending or must-have lines"
kind = "text"
placeholder = "Ending or must-have lines (optional)"

[[fields]]
id = "avoid"
label = "Avoid"
kind = "text"
placeholder = "Avoid (optional): topics, words, characters"

[[fields]]
id = "extra"
label = "Script or extra guidance"
kind = "textarea"
placeholder = "Full script or any extra guidance (optional, added at the end)"
```

Create `reelcut/workflows/viral.txt`:

```text
Make a viral 3D Roblox story Short (vertical 1080x1920) in the style of the channels pulling 80-170 million views a week (Gneef, studby): "In this world, ..." stories, a fast high-pitched narrator, blocky avatars, a cut about every second. Build it with the Town Story Engine in ~/tools/town-story-engine: read its CLAUDE.md, bounce/STORY_PIPELINE.md, bounce/STYLE.md, the make-town-video and town-story-scripts skills, and the house/*.py tools before doing anything. The finished reel bounce/clips/homework_deadline shows our working setup.

SKILLS (load each when its step comes up): roblox-story-tailor (premise, script), roblox-narrator-voice (voice, pace, pitch), roblox-render-qa (test frames, final check), roblox-reference-breakdown (measure any reference or our render), gemini-watch (Gemini watches and listens to a video for you, since you can't hear).

THE TARGET (measured from 10 viral references; hit these, then check them with measure_reel.py)
- Format: the references run 122-137 s with 507-593 words; shorter is fine when I ask for it (length below).
- Picture: {{fps}} fps, 1080x1920. Median shot about 1.0 s, 100% hard cuts (about 45-60 a minute; 85-125 in a 2-minute Short), no shot over 3 s. 82-97% of sentence starts land on a cut: the picture is locked to the narration. A slow push-in on nearly every shot; held poses with short eased moves between them.
- Narration: 241-282 words a minute (4-5 words a second), one narrator reads every line (quotes too), pauses cut so speech fills 85-89% of the runtime, high-pitched cartoon delivery (median 179-212 Hz).
- Story: line 1 is "In this world," (or "In this town,") + one impossible rule + its consequence, in 12 words or fewer. Line 2 begins "You see,". Then a quick list of gags that show the rule, then the story: a kid narrator, one friend, a deadline, a loophole found in the rule itself, and a last line that calls back to an early detail.
- Look: 6-part blocky Roblox bodies (head, torso, two arms, two legs, no elbows or knees) with proper hair and detailed clothing textures (the engine's catalogue clothing; knit, denim, plaid, stripes); original flat drawn faces swapped whole per shot, 12-25 expressions per video, no lip sync; 7-20 sets with 20-60 props, built from simple parts, readable text on up to ~50 of them; cinematic light (warm key, soft fill, rim light, haze, bloom, a little focus blur), never flat grey.
- Captions: one word at a time, white, heavy, centred, black outline, off the faces, spelled from the script (not from speech recognition: the references' auto-caption typos look cheap).
- No hands or arms melting into bodies: run a no-clipping check on every pose so limbs clear the torso. This was the tutorial's worst first-draft flaw; its other fixes were flickering surfaces and falling 3D text.

STEPS
1. Story: with roblox-story-tailor and the tailoring below, pitch where anything is blank, then write the script. Count the words. Show me the title, the script and a one-line shot idea per sentence, and wait for my OK before voicing. If I give a script below, use it word for word and only flag lines the engine can't show.
2. Voice:
{{#eq voice "rant"}}   - Fish Audio voice "roblox rant" (reference_id 5355e61fa47849b4bac5a3417837eb58) on the free model s2.1-pro-free, exactly as the town prompt sets it up: provider fish in settings.json, key in keys.env (never print it), header model: s2.1-pro-free on every request. Never use OpenAI.
   - Then still match the reference pace and pitch with the roblox-narrator-voice skill (speed-up without chipmunking).{{else}}   - Callan on Higgsfield text-to-speech (an ElevenLabs voice; the tutorial's pick after testing). Use the Higgsfield MCP generate_audio with the higgsfield-rules skill loaded first: find Callan with list_voices, estimate_audio_cost before generating, and tell me the credit cost and get my OK before the first generation of the session.
   - Then follow the roblox-narrator-voice skill: cut the pauses and apply one plain speed-up that raises pitch and pace together (no pitch-preserving stretch). The tutorial took Callan from 147 Hz and 159 wpm raw to 198 Hz and 250 wpm with ~1.3-1.36x. Measure, don't guess: done when the narration is 241-282 words a minute and the median pitch sits in 179-212 Hz. If Higgsfield is unavailable, say so and fall back to Fish "roblox rant" on s2.1-pro-free (the town prompt's setup), never OpenAI. Free local voices (Kokoro, edge) are what the tutorial's failed first draft used.{{/eq}}
   Re-time words with house/align_whisper.py <clip> --tail 1.5 and check every word it reports as guessed.
3. Faces and cast: list the expressions the script needs (shock, smug, crying, furious, evil, pleasure, naughty, determined...) and make the missing ones the engine's way (new-character skill, assets/generated/faces). Original faces, not copied from the channels.
4. Staging: plan.json via a tools/make_plan.py in the clip (start from house/example_make_plan.py). One shot per sentence or faster, each sentence start on a cut (82-97%), a push-in on each, a face swap whenever the feeling changes. make_video.py check <clip> must report 0 problems.
5. Test frames: render only the beats you changed at low res (SEG=i bounce/run.py <clip>/story.py --fps 24 --res 540x960 --samples 8 --sheet-only --out <scratch dir>), then run the roblox-render-qa checklist on the sheets yourself (limb clipping, flicker, floating or falling text and props included) and fix what fails before any full render.
6. Render at {{fps}} fps. house/render_all.py and the post step are written for 24 fps: add an --fps option that passes through to bounce/run.py, story_render.py and modal_render.py, and prove it on one beat (frame count = duration x {{fps}}, audio in sync) before the rest. {{fps}} fps costs about {{fps_ratio}}x the 24 fps render time.
   A new story re-renders every beat, so use Modal (.venv/bin/python modal_render.py <clip> --no-post, profile jp-mak44, L4): tell me the estimate first (~55 GPU-s per 24 fps beat on L4, scale by fps). Small fixes stay local on the RTX 5070. Then story_render.py --only-post with the music.
7. Audio: an instrumental bed 18 dB under the voice (the tutorial then lowered it 5 dB more; try --music-db 18 and 23 and ask me) from house/music_in_this_town.mp3 unless I give another, plus short sound effects on key picture beats (stamps, doors, cars). No repeated clicks: the tutorial had to remove its blink clicks.
8. Check: measure_reel.py on out.mp4 and report each number next to its target; run gemini-watch on the final with the review prompt in the roblox-render-qa skill (pace, pitch, mix, anything that looks broken) and fix what it finds that you can confirm in frames. Look at a contact sheet yourself. You can't hear audio: give me the timestamps to listen to.

DELIVER
- Copy out.mp4 to ~/Videos/Roblox stories/<slug>/<slug>_vN.mp4 with a NEW file name every time (Reelcut shows a black preview when a file is overwritten). Make or point <slug>.reel's one clip at it (path, out and sourceDuration = its length; words empty, captions are burned in).
- Reelcut: list_app_instances. If the window has unsaved edits, check them with get_app_state first, then app_backend_save and app_backend_open_file (never discard_unsaved). Screenshot to confirm the new length.
- Never post or schedule unless I say so. When I do, ask if the date or time is ambiguous (times are EST) and confirm the posts in the scheduled list.
- Give me 3 titles (curiosity, under 60 characters, no spoilers of the twist) and a caption with 5 hashtags.

GOTCHAS
- Run Python as ~/tools/town-story-engine/.venv/bin/python (3.12). Blender 5.0.1 in ~/tools/blender-dl (4.x fails). setup_check.py must say ALL READY.
- Never pkill or pgrep -f a pattern that also appears in your own command. rm with a variable: "${VAR:?}".
- You stay the orchestrator. Hand repetitive checks (per-shot frame checks, reference analysis) to Sonnet subagents with exact file paths and a pass/fail question each, so the session doesn't burn its usage limits.

STORY TAILORING (what I want this one to be; anything blank is yours to decide, and you pitch me three options for it first)
- Rule / premise: {{#if rule}}{{rule}}{{else}}pitch three "In this world," rules first, each with its consequence and the loophole it sets up; I pick one.{{/if}}
- Story shape: {{#if storyType}}{{storyType.text}}{{else}}pitch it with the rule; say which shape each pitch is (heartfelt loophole, comedy chaos, underdog vs villain, mystery twist, karma).{{/if}}
- Length: {{length}} s, about {{words}} words at ~4.2 words a second, about {{length}} shots.
- Narrator: {{narrator.text}}
{{#if cast}}- Cast and places: {{cast}}
{{/if}}- Stakes / deadline: {{#if stakes}}{{stakes}}{{else}}yours: one person the narrator loves and a clock (leaving tomorrow, midnight reset, the test at 9).{{/if}}
- Callback motif: {{#if motif}}{{motif}}{{else}}yours: one small repeatable picture planted early that comes back in the last line (like three flashlight blinks).{{/if}}
{{#if endingType}}- Ending type: {{endingType.text}}
{{/if}}{{#eq plug "textink"}}- Plug: one TextInk beat that is part of the plot, not an ad break ("...pasted it into Text Ink, and it came out in real handwriting!"), using the screen recordings in ~/Videos/TextInk clips/screen-recording spliced in with house/screen_splice.py as the town prompt does; the last line still lands the story, then "Text Ink dot C A."{{else}}{{#eq plug "custom"}}- Plug: {{#if plugText}}{{plugText}}{{else}}ask me what to plug{{/if}}. Make it part of the plot, never an ad break; the story's last line still wins.{{else}}- Plug: none. A pure story for a faceless story channel.{{/eq}}{{/eq}}
{{#if ending}}- Ending / must-have lines: {{ending}}
{{/if}}{{#if avoid}}- Avoid: {{avoid}}
{{/if}}
EXTRA GUIDANCE:{{#if extra}}
{{extra}}{{/if}}
```

Create `reelcut/workflows/town.toml`:

```toml
id = "town"
title = "Town story"
order = 2
template = "town.txt"
description = "One prompt for a fresh Claude session: the Town Story Engine (Blender) with our house settings. The roblox rant narrator on Fish's free model, your HUSS HUSS HUSS chant, the In this town music, the bed-gag staging, the TextInk screen recordings, the fast local render, and Modal for full renders. It shows you the script before voicing and never posts unless you say so."

[[fields]]
id = "story"
label = "Story or extra guidance"
kind = "textarea"
placeholder = "The story, a script, or any extra guidance (optional, added at the end)"
```

Create `reelcut/workflows/town.txt`:

```text
Make an "In this town" TextInk reel with the Town Story Engine, using our exact house settings below. Work in ~/tools/town-story-engine and follow its own guide: read CLAUDE.md, .claude/skills/make-town-video and town-story-scripts, bounce/STORY_PIPELINE.md, the docstring at the top of bounce/tools/plan_story.py, and house/*.py before doing anything. The finished reference reel is bounce/clips/homework_deadline (plan, timings, tools/): copy its patterns.

SETUP (already installed: check, don't reinstall)
- Always run Python as ~/tools/town-story-engine/.venv/bin/python (3.12; the system Python is too new for the engine's packages).
- Blender 5.0.1 is at ~/tools/blender-dl/blender-5.0.1-linux-x64 and settings.json points to it (Blender 4.x fails: the engine sets BLENDER_EEVEE). Run setup_check.py once; it must say ALL READY.

SCRIPT
- Starts "In this town," with the rule in the first sentence. One narrator reads every line, quotes included (no separate character voices). About 4 words a second. Ends on "Text Ink dot C A."
- Keep a TextInk beat: "He pasted his essay into Text Ink, and it came out in real handwriting!" (or the same idea in the story's words); the screen recordings play over it.
- If I give a script below, use it word for word; only flag lines the engine can't show. If I give an idea, write the script with the town-story-scripts skill. Show me the script and title and wait for my OK before voicing.

VOICE
- Fish Audio voice "roblox rant" (reference_id 5355e61fa47849b4bac5a3417837eb58) on the free model s2.1-pro-free: settings.json already has provider fish, the key is in keys.env (never print it or ask for it in chat). Every Fish request must send the header model: s2.1-pro-free, or Fish bills the paid model. Never use OpenAI.
- make_video.py voice <clip> --target <seconds>, then house/align_whisper.py <clip> --tail 1.5 (the engine's aligner misses ~40% of this narrator's words; this re-times them with Whisper and holds the end card). Check the words it reports as guessed.

HUSS HUSS HUSS
- house/add_huss.py <clip> --after "<last words before the chant>" (repeatable). It inserts house/huss_chant.wav, the user's own HUSS voice with the music removed, in the exact rhythm, 0.08 s after the line and 0.15 s before the next (a little pause, not much). Never patch in other meme audio or re-voice the chant with TTS.
- Use it at the frantic moments: while the lead works by hand (e.g. after "sprinted to his desk,") and while they use TextInk (after "into Text Ink,"). Append the six HUSS! words it adds to that beat's text in plan.json and stage action under them (writing: sit on desk_chair, draw with item pencil, faces furious then evil).

MUSIC
- Copy house/music_in_this_town.mp3 to <clip>/audio/music.mp3; mix it 14 dB under the voice (--music-db 14).

STAGING (plan.json, written by a tools/make_plan.py in the clip; start from house/example_make_plan.py)
- 24 fps (the engine's default; don't change it), 1080x1920, final quality = make_video.py final settings (samples 24).
- Cast: lead remy, mom = mom, professor = teacher, neighbour = gary, extras grandma and dad. Sets: bedroom (bed on the -x wall, desk on the +x wall with seat desk_chair), driveway, school_hall, school_front.
- Engine additions you can use: props duvet, duvet_lump (a bump moved with a path), desk_chair, essay_messy, pencil; faces pleasure and naughty; signs pad themselves evenly around the text.
- Bed gag: top-down medium shot (height top, az -20) so face, phone and blanket bump all read. Phone arm out to the side with pose {"rarm.swing": 95, "rarm.raise": 40, "rarm.twist": -30, "head.nod": -10, "head.turn": -25}, keep true, hold phone; the other hand is the duvet_lump bobbing under the duvet (pos y 0.0, covers him to the chest); faces pleasure / naughty.
- Desk shots: keep the camera az between -20 and -45; from further round the +x wall is cut away and the desk disappears.
- make_video.py check <clip> must report 0 problems. Before any full render, test-render only the beats you changed at low res (SEG=i bounce/run.py <clip>/story.py --fps 24 --res 540x960 --samples 8 --sheet-only --out <scratch dir>) and look at the frames yourself.

TEXTINK SCREEN RECORDINGS
- ~/Videos/TextInk clips/screen-recording: pasting-essay-into-textink-editor-01.mov from 0.2 s, then essay-copy-to-handwritten-page-full-run-01.mov from 15.6 s (the handwritten page). house/screen_splice.py drops them into the TextInk beat after rendering, so captions, grade and mix still go on top. Stage something simple in that beat and waive "handwriting" with not_shown.

RENDER (local by default, on the RTX 5070)
- .venv/bin/python house/render_all.py <clip> --splice "--beat <TextInk beat> --piece pasting-essay-into-textink-editor-01.mov@0.2 --piece essay-copy-to-handwritten-page-full-run-01.mov@15.6 --split-before HUSS!" (run it in the background). It renders 4 beats at a time, skips beats whose animation is unchanged, splices, then runs the caption/mix step once on all CPU cores. A full ~38 s reel is ~15 min of beats + ~2.5 min post; small fixes ~5-7 min. Never use make_video.py final for a clip with a splice (it mixes before the splice).
- Audio-only changes with the same word timings (chant, music, pauses): only bounce/tools/story_render.py <clip> --res 1080x1920 --only-post --music-db 14 (~2.5 min).

MODAL (only when most beats change: a new story or a new voice)
- .venv/bin/python modal_render.py <clip> --no-post (Modal profile jp-mak44; --gpu L4 default, L40S faster). One GPU per beat, all at once. The first run of a session spends ~3 min building the image; a beat is ~55 GPU-seconds on L4; roughly $0.25-1 a reel. Then house/screen_splice.py <clip> ... and story_render.py --only-post as above.
- For small fixes stay local: Modal is slower than the 5070 for a few beats. Give me the cost estimate before the first Modal run of a session.

DELIVER
- Copy out.mp4 to ~/Videos/TextInk remixes/<slug>/<slug>_vN.mp4 with a NEW file name every time (Reelcut shows a black preview when a file is overwritten). Point <slug>.reel's one clip at it (path, out and sourceDuration = its length); its words list stays empty because captions are burned in.
- Reelcut: list_app_instances. If the window says it has unsaved edits, check them with get_app_state first, then app_backend_save and app_backend_open_file (never discard_unsaved). Screenshot to confirm the new length.
- Look at a contact sheet of the final yourself. You can't hear audio: say so and give me the timestamps to listen to (each chant, the end card).
- Never post or schedule unless I say so. When I do: app_backend_post_file to instagram and facebook, caption "<one-line hook> textink.ca", hashtags "#fyp #school #studytok #handwriting #homework #textink"; ask if the date or time is ambiguous (times are EST); then confirm both posts in the scheduled list (Facebook lands in ~/.config/reelcut/scheduled-direct.json).

GOTCHAS
- Never pkill or pgrep -f a pattern that also appears in your own command (it kills your shell or never ends).
- rm with a variable: write "${VAR:?}".
- After a timing change on beats rendered before the skip-unchanged cache existed, run bounce/tools/stamp_cache.py <clip> first so only changed beats re-render.

MY STORY / EXTRA GUIDANCE:{{#if story}}
{{story}}{{/if}}
```

Create `reelcut/workflows/blockframe.toml` (only step names and file paths; the course text stays in the copied files):

```toml
id = "blockframe"
title = "BlockFrame Roblox movie"
order = 3
builder = "blockframe"
description = "The BlockFrame Academy route: story ideas, script, voice, the Master Prompt, then Claude Code makes the video with the BlockFrame Starter Kit in Blender, fixes, and posting text. Pick a step, tailor it once, and copy. Steps 1-4 and 7-8 go to ChatGPT or Claude; 0, 5 and 6 go to a fresh Claude Code session. The course prompt texts ship in reelcut/workflows/blockframe/ (private repo only)."

# Each step's option text is the course prompt file it fills, relative to reelcut/workflows/blockframe/.
[[fields]]
id = "which"
label = "Step"
kind = "select"
default = "video"

[[fields.options]]
id = "setup"
label = "0 · Setup test (Claude Code)"
text = "prompts/setup-test.md"

[[fields.options]]
id = "ideas"
label = "1 · Story ideas (ChatGPT or Claude)"
text = "prompts/story-ideas.md"

[[fields.options]]
id = "script"
label = "2 · Voiceover script (same chat)"
text = "prompts/voiceover-script.md"

[[fields.options]]
id = "voice"
label = "3 · Voice design (ElevenLabs)"
text = "prompts/voice-design.md"

[[fields.options]]
id = "master"
label = "4 · Master Prompt (ChatGPT fills it in)"
text = "prompts/master-prompt.md"

[[fields.options]]
id = "video"
label = "5 · Make the video (Claude Code + kit)"
text = "prompts/make-video.md"

[[fields.options]]
id = "fix"
label = "6 · Fix scenes (Claude Code)"
text = "prompts/fix-scene.md"

[[fields.options]]
id = "publish"
label = "7 · Captions, titles, tags"
text = "prompts/publish.md"

[[fields.options]]
id = "thumb"
label = "8 · Custom thumbnail (image AI)"
text = "prompts/thumbnail.md"

[[fields]]
id = "idea"
label = "Idea or hook"
kind = "text"
placeholder = "Idea or hook: In this town, everyone gets a robot on their 10th birthday. Except me."

[[fields]]
id = "genre"
label = "Genre"
kind = "select"
default = ""

[[fields.options]]
id = ""
label = "Any genre"

[[fields.options]]
id = "mystery"
label = "Mystery"

[[fields.options]]
id = "comedy"
label = "Comedy"

[[fields.options]]
id = "adventure"
label = "Adventure"

[[fields.options]]
id = "emotional"
label = "Emotional"

[[fields.options]]
id = "horror"
label = "Light horror (spooky-fun)"

[[fields]]
id = "world"
label = "World"
kind = "select"
default = ""

[[fields.options]]
id = ""
label = "Let it pick"

[[fields.options]]
id = "street"
label = "Suburban street (kit)"

[[fields.options]]
id = "city"
label = "City (kit)"

[[fields.options]]
id = "candyland"
label = "Candyland"

[[fields.options]]
id = "sky-islands"
label = "Sky Islands"

[[fields.options]]
id = "underwater-city"
label = "Underwater City"

[[fields.options]]
id = "lava-island"
label = "Lava Island"

[[fields.options]]
id = "moon-base"
label = "Moon Base"

[[fields.options]]
id = "pirate-cove"
label = "Pirate Cove"

[[fields]]
id = "length"
label = "Length (s)"
kind = "number"
default = 120
min = 15
max = 300

[[fields]]
id = "narrator"
label = "Narrator"
kind = "select"
default = "first"

[[fields.options]]
id = "first"
label = "First person"
text = "first person (the main character tells the story)"

[[fields.options]]
id = "second"
label = "Second person"
text = "second person (\"you\", so viewers feel inside the story)"

[[fields.options]]
id = "third"
label = "Third person"
text = "third person, about the main character"

[[fields]]
id = "ending"
label = "Ending"
kind = "select"
default = "complete"

[[fields.options]]
id = "complete"
label = "Complete ending"
text = "a complete ending with a satisfying payoff that answers the main question"

[[fields.options]]
id = "cliffhanger"
label = "Cliffhanger"
text = "a cliffhanger for part 2: stop on a moment that gives viewers a real reason to come back"

[[fields]]
id = "mp3"
label = "MP3"
kind = "text"
placeholder = "Voiceover path (blank: made later)"

[[fields]]
id = "cast"
label = "Cast (pack design prompts are pasted in word for word)"
kind = "multi"
default = ""

[[fields.options]]
id = "jake"
label = "Jake"

[[fields.options]]
id = "mia"
label = "Mia"

[[fields.options]]
id = "zombie"
label = "Zombie"

[[fields.options]]
id = "explorer"
label = "Explorer"

[[fields.options]]
id = "tycoon"
label = "Tycoon"

[[fields.options]]
id = "robot"
label = "Robot Buddy"

[[fields]]
id = "otherCast"
label = "Other characters"
kind = "text"
placeholder = "Other characters (optional): Grandpa Joe, 70, grey beard, green cardigan"

[[fields]]
id = "fixes"
label = "What's wrong (step 6)"
kind = "multi"
# options come from blockframe/prompts/fixes.txt at run time

[[fields]]
id = "script"
label = "Voiceover script"
kind = "textarea"
placeholder = "Voiceover script, once you have it (one sentence per line)"

[[fields]]
id = "extra"
label = "Extra guidance"
kind = "textarea"
placeholder = "Extra guidance (optional): the filled-in Master Prompt from ChatGPT, scene numbers to fix, mood, must-have lines"
```

- [ ] **Step 7: Run the workflow tests**

Run: `uv run pytest tests/test_workflows.py -q`
Expected: all PASS. The parity tests must PASS, not SKIP, on this machine (node is at `~/.local/share/mise/installs/node/26.13.1/bin/node`; put it on PATH if `which node` finds nothing). A parity failure means a template differs from the old app's prompt: fix the template, never the test.

- [ ] **Step 8: Write the Workflows API**

Create `reelcut/studio/api_workflows.py`:

```python
"""Workflows page API: the Roblox prompt cards, filled live, copied, or run in Claude or Codex."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from ..workflows import blockframe, engine
from . import agents, routes
from .routes import App

FOLDER = Path(engine.__file__).resolve().parent


def cards() -> dict[str, engine.Workflow]:
    return {w.id: w for w in engine.load_all(FOLDER)}


def fill(card: engine.Workflow, values: dict[str, Any]) -> str:
    if card.builder == "blockframe":
        return blockframe.build(card, values)
    if card.builder == "template":
        return engine.fill(card, values)
    raise ValueError(f"{card.id}: unknown builder {card.builder!r}")


def _request(body: dict[str, Any]) -> tuple[engine.Workflow, dict[str, Any]]:
    found = cards()
    card_id = str(body.get("id", ""))
    if card_id not in found:
        raise ValueError(f"there is no workflow {card_id!r}")
    values = body.get("values") or {}
    if not isinstance(values, dict):
        raise ValueError("values must be an object")
    return found[card_id], values


@routes.get("/api/workflows")
def list_workflows(app: App, query: dict[str, str]) -> dict[str, Any]:
    out = []
    for card in cards().values():
        data = card.as_dict()  # option texts (course file paths, prompt sentences) stay on the server
        if card.builder == "blockframe":
            fixes = blockframe.fix_options(blockframe.reader(blockframe.DEFAULT_DIR))
            for f in data["fields"]:
                if f["id"] == "fixes":
                    f["options"] = [{"id": o.id, "label": o.label} for o in fixes]
        out.append(data)
    return {"ok": True, "workflows": out, "agents": agents.available()}


@routes.post("/api/workflows/render")
def render_prompt(app: App, body: dict[str, Any]) -> dict[str, Any]:
    card, values = _request(body)
    return {"ok": True, "prompt": fill(card, values)}


@routes.post("/api/workflows/run")
def run_prompt(app: App, body: dict[str, Any]) -> dict[str, Any]:
    card, values = _request(body)
    agents.launch(app.root, str(body.get("agent", "claude")), fill(card, values))
    return {"ok": True}
```

In `reelcut/studio/app.py` set:

```python
PAGE_MODULES: tuple[str, ...] = ("api_reels", "api_media", "api_schedule", "api_results", "api_workflows")
```

- [ ] **Step 9: Write the Workflows page**

Create `reelcut/studio/ui/workflows.js` (values are remembered per card in localStorage):

```js
"use strict";
(() => {
  const W = { built: false, cards: [], agents: [], timers: {} };
  const view = () => $("#view-workflows");
  const key = (id) => `rs.wf.${id}`;
  const saved = (id) => { try { return JSON.parse(localStorage.getItem(key(id)) || "{}"); } catch { return {}; } };
  const wide = (f) => f.kind === "textarea" || f.kind === "multi";

  function fieldHtml(f, values) {
    const v = values[f.id] ?? f.default ?? "";
    const name = `data-field="${esc(f.id)}"`;
    const label = `<label>${esc(f.label)}</label>`;
    if (f.kind === "select") {
      return label + `<select ${name}>${f.options.map((o) => `<option value="${esc(o.id)}" ${String(v) === o.id ? "selected" : ""}>${esc(o.label)}</option>`).join("")}</select>`;
    }
    if (f.kind === "multi") {
      if (!f.options.length) return "";
      const on = Array.isArray(v) ? v : String(v).split(",").map((s) => s.trim()).filter(Boolean);
      return label + `<div ${name} data-multi="1">${f.options.map((o) => `<label class="inline"><input type="checkbox" value="${esc(o.id)}" ${on.includes(o.id) ? "checked" : ""}>${esc(o.label)}</label>`).join("")}</div>`;
    }
    if (f.kind === "textarea") return label + `<textarea ${name} rows="3" placeholder="${esc(f.placeholder)}">${esc(v)}</textarea>`;
    const num = f.kind === "number" ? ` type="number"${f.min !== null ? ` min="${f.min}"` : ""}${f.max !== null ? ` max="${f.max}"` : ""}` : "";
    return label + `<input ${name}${num} value="${esc(v)}" placeholder="${esc(f.placeholder)}">`;
  }

  function readValues(cardEl) {
    const out = {};
    $$("[data-field]", cardEl).forEach((el) => {
      out[el.dataset.field] = el.dataset.multi ? $$("input:checked", el).map((i) => i.value) : el.value;
    });
    return out;
  }

  function build() {
    view().innerHTML = `<div class="page">
      <div class="row"><b>Workflows</b><span class="muted small">Roblox prompt cards: fill one in, then copy the prompt or run it in Claude or Codex (a terminal opens in the workspace).</span></div>
      <div class="cards" id="wf-cards" style="margin-top:12px"></div></div>`;
    W.built = true;
  }

  function cardHtml(c) {
    const values = saved(c.id);
    const runs = ["claude", "codex"].map((a) => `<button data-act="run" data-agent="${a}" ${W.agents.includes(a) ? "" : 'disabled title="not installed"'}>Run in ${a === "claude" ? "Claude" : "Codex"}</button>`).join("");
    return `<div class="card" data-card="${esc(c.id)}">
      <div class="row"><b>${esc(c.title)}</b><span class="spacer"></span><button data-act="reset" class="ghost small">Reset</button></div>
      <p class="muted small">${esc(c.description)}</p>
      <div class="grid2">${c.fields.filter((f) => !wide(f)).map((f) => `<div>${fieldHtml(f, values)}</div>`).join("")}</div>
      ${c.fields.filter(wide).map((f) => fieldHtml(f, values)).join("")}
      <div class="row" style="margin-top:10px"><button data-act="copy" class="primary">Copy prompt</button>${runs}
        <span class="spacer"></span><span class="muted small" data-count></span></div>
      <pre class="prompt" data-prompt></pre></div>`;
  }

  async function load() {
    const d = await api("/api/workflows");
    W.cards = d.workflows;
    W.agents = d.agents;
    $("#wf-cards").innerHTML = W.cards.map(cardHtml).join("");
    $$("[data-card]").forEach((el) => {
      el.addEventListener("input", () => changed(el));
      el.addEventListener("change", () => changed(el));
      el.addEventListener("click", (e) => { const b = e.target.closest("button[data-act]"); if (b) act(el, b); });
      preview(el);
    });
  }

  function changed(el) {
    localStorage.setItem(key(el.dataset.card), JSON.stringify(readValues(el)));
    clearTimeout(W.timers[el.dataset.card]);
    W.timers[el.dataset.card] = setTimeout(() => preview(el), 250);
  }

  async function fillPrompt(el) {
    const { prompt } = await post("/api/workflows/render", { id: el.dataset.card, values: readValues(el) });
    return prompt;
  }

  async function preview(el) {
    try {
      const text = await fillPrompt(el);
      $("[data-prompt]", el).textContent = text;
      $("[data-count]", el).textContent = `${text.split(/\s+/).filter(Boolean).length} words`;
    } catch (e) {
      $("[data-prompt]", el).textContent = e.message;
    }
  }

  async function act(el, btn) {
    if (btn.dataset.act === "reset") {
      localStorage.removeItem(key(el.dataset.card));
      await load();
      return;
    }
    await busy(btn, async () => {
      if (btn.dataset.act === "copy") {
        await copyText(await fillPrompt(el));
      } else {
        await post("/api/workflows/run", { id: el.dataset.card, values: readValues(el), agent: btn.dataset.agent });
        toast(`Opened ${btn.dataset.agent} in a terminal`);
      }
    });
  }

  Pages.workflows = {
    show() { if (!W.built) { build(); load().catch((e) => toast(e.message, true)); } },
    tick() {},
  };
})();
```

In `reelcut/studio/ui/index.html`, add after the results script tag:

```html
<script src="/ui/workflows.js"></script>
```

- [ ] **Step 10: Run the tests**

Run: `uv run pytest tests/test_workflows.py tests/test_studio_workflows.py tests/test_studio_ui.py -q`
Expected: all PASS.
Run: `uv run pytest -m "not slow" -q`
Expected: all PASS.

- [ ] **Step 11: Commit**

Check that the repo is still private (Step 1's command prints `PRIVATE`), then:

```bash
git add reelcut/workflows reelcut/studio/api_workflows.py reelcut/studio/app.py reelcut/studio/ui tests/test_workflows.py tests/js/run_workflow.mjs tests/test_studio_workflows.py
git commit -m "Reel Studio: Workflows page with the Viral Roblox story, Town story and BlockFrame prompt cards" -m "The BlockFrame course files are copied from the blockframe-video skill; this repo must stay private." -m "Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```

---

### Task 15: Launcher, Omarchy installer (written, not run) and the app icon

**Files:**
- Create: `reelcut/studio/icon.py`, `bin/reel-studio`, `bin/install-omarchy-app`, `assets/icon.png` (generated)
- Modify: `reelcut/studio/commands.py` (`icon`)
- Test: `tests/test_studio_launcher.py`

**Interfaces:**
- Consumes: `app.ICON` (= `<repo>/assets/icon.png`, served as `/favicon.png`), `GET /api/ping`.
- Produces:
  - `icon.DEFAULT` (= `<repo>/assets/icon.png`), `icon.make_icon(out=DEFAULT, size=256) -> Path`.
  - CLI: `reelcut icon [--out PATH]`.
  - `bin/reel-studio [--server-only]`: starts `uv run --project <repo> reelcut app --port 8766` (port from `$REEL_STUDIO_PORT`, default 8766) when `/api/ping` doesn't answer, logs to `~/.local/state/reel-studio/server.log`, then opens the window with `omarchy-launch-webapp` (or `xdg-open`).
  - `bin/install-omarchy-app`: makes the icon and runs `omarchy-webapp-install "Reel Studio" "http://127.0.0.1:8766/" <icon> <launcher>`. **No task runs it**; the coordinator installs at the end.

- [ ] **Step 1: Write the failing tests**

Create `tests/test_studio_launcher.py`:

```python
import os
import subprocess
from pathlib import Path

from PIL import Image

from reelcut.cli import main
from reelcut.studio.icon import make_icon

ROOT = Path(__file__).resolve().parents[1]
LAUNCHER = ROOT / "bin/reel-studio"
INSTALLER = ROOT / "bin/install-omarchy-app"


def test_scripts_parse_and_are_executable():
    for script in (LAUNCHER, INSTALLER):
        subprocess.run(["bash", "-n", str(script)], check=True, timeout=10)
        assert os.access(script, os.X_OK), script


def test_installer_uses_omarchys_installer_on_port_8766():
    text = INSTALLER.read_text()
    assert 'omarchy-webapp-install "Reel Studio" "http://127.0.0.1:8766/" "$ROOT/assets/icon.png" "$ROOT/bin/reel-studio"' in text
    assert "reelcut icon" in text


def stub(folder, name, body):
    path = folder / name
    path.write_text("#!/bin/bash\n" + body + "\n")
    path.chmod(0o755)


def run_launcher(tmp_path, server_up):
    """Runs bin/reel-studio with stand-ins for curl, uv and the window opener: nothing real starts."""
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    flag = tmp_path / "server-started"
    if server_up:
        flag.touch()
    stub(bin_dir, "curl", f'[ -e "{flag}" ]')
    stub(bin_dir, "uv", f'echo "$@" > "{tmp_path}/uv-args"; touch "{flag}"')
    stub(bin_dir, "omarchy-launch-webapp", f'echo "$@" > "{tmp_path}/opened"')
    env = {"PATH": f"{bin_dir}:/usr/bin:/bin", "HOME": str(tmp_path), "XDG_STATE_HOME": str(tmp_path / "state")}
    subprocess.run([str(LAUNCHER)], env=env, check=True, timeout=20, capture_output=True)
    return tmp_path


def test_launcher_reuses_a_running_server(tmp_path):
    out = run_launcher(tmp_path, server_up=True)
    assert (out / "opened").read_text().strip() == "http://127.0.0.1:8766/"
    assert not (out / "uv-args").exists()


def test_launcher_starts_the_server_first(tmp_path):
    out = run_launcher(tmp_path, server_up=False)
    assert (out / "uv-args").read_text().split() == ["run", "--project", str(ROOT), "reelcut", "app", "--port", "8766"]
    assert (out / "opened").read_text().strip() == "http://127.0.0.1:8766/"
    assert (out / "state/reel-studio/server.log").exists()


def test_icon(tmp_path):
    path = make_icon(tmp_path / "icon.png")
    img = Image.open(path)
    assert img.size == (256, 256) and img.mode == "RGBA"
    assert img.getpixel((0, 0))[3] == 0  # transparent corners
    assert img.getpixel((128, 128)) == (255, 90, 54, 255)  # the play triangle
    assert img.getpixel((100, 60)) == (22, 22, 26, 255)  # the phone
    assert main(["icon", "--out", str(tmp_path / "cli.png")]) == 0
    assert (tmp_path / "cli.png").is_file()
```

- [ ] **Step 2: Run them to see them fail**

Run: `uv run pytest tests/test_studio_launcher.py -q`
Expected: FAIL with `ModuleNotFoundError: No module named 'reelcut.studio.icon'`.

- [ ] **Step 3: Write the icon**

Create `reelcut/studio/icon.py`:

```python
"""The Reel Studio app icon: a play button on a phone, on the accent colour. Drawn with Pillow."""

from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageDraw

SIZE = 256
ACCENT = (255, 90, 54, 255)
DARK = (22, 22, 26, 255)
DEFAULT = Path(__file__).resolve().parents[2] / "assets" / "icon.png"


def make_icon(out: Path = DEFAULT, size: int = SIZE) -> Path:
    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    s = size / SIZE
    draw.rounded_rectangle((16 * s, 16 * s, 240 * s, 240 * s), radius=56 * s, fill=ACCENT)
    draw.rounded_rectangle((84 * s, 40 * s, 172 * s, 216 * s), radius=18 * s, fill=DARK)
    draw.polygon([(112 * s, 96 * s), (112 * s, 160 * s), (152 * s, 128 * s)], fill=ACCENT)
    out = Path(out)
    out.parent.mkdir(parents=True, exist_ok=True)
    img.save(out, "PNG")
    return out
```

In `reelcut/studio/commands.py`, add to the end of `add_parsers`:

```python
    p = sub.add_parser("icon", help="draw the Reel Studio app icon")
    p.add_argument("--out", help="PNG path (default: assets/icon.png in the repo)")
```

Add the handler above `COMMANDS` and register it (`"icon": cmd_icon`):

```python
def cmd_icon(args: argparse.Namespace) -> int:
    from .icon import DEFAULT, make_icon

    print(make_icon(Path(args.out) if args.out else DEFAULT))
    return 0
```

and add `from pathlib import Path` to the imports of `commands.py`.

- [ ] **Step 4: Write the launcher**

Create `bin/reel-studio`:

```bash
#!/bin/bash
# Launch Reel Studio as an Omarchy app window. Starts the local server on first launch;
# later launches reuse it. The server exits on its own 30 min after the last window closes.
set -euo pipefail

ROOT="$(cd "$(dirname "$(readlink -f "${BASH_SOURCE[0]}")")/.." && pwd)"
PORT="${REEL_STUDIO_PORT:-8766}"
URL="http://127.0.0.1:${PORT}/"
STATE="${XDG_STATE_HOME:-$HOME/.local/state}/reel-studio"
UV="$(command -v uv || echo "$HOME/.local/bin/uv")"

up() { curl -fs -o /dev/null --max-time 1 "${URL}api/ping"; }

if ! up; then
  mkdir -p "$STATE"
  cd "$ROOT"
  setsid "$UV" run --project "$ROOT" reelcut app --port "$PORT" >>"$STATE/server.log" 2>&1 </dev/null &
  for _ in $(seq 1 100); do up && break; sleep 0.1; done
  if ! up; then
    msg="Reel Studio didn't start: see $STATE/server.log"
    command -v notify-send >/dev/null && notify-send -u critical "Reel Studio" "$msg"
    echo "$msg" >&2
    exit 1
  fi
fi

[[ "${1:-}" == "--server-only" ]] && exit 0
if command -v omarchy-launch-webapp >/dev/null; then
  exec omarchy-launch-webapp "$URL"
fi
exec xdg-open "$URL"
```

- [ ] **Step 5: Write the installer (do not run it)**

Create `bin/install-omarchy-app`:

```bash
#!/bin/bash
# Add Reel Studio to the Omarchy app launcher (SUPER + SPACE), using Omarchy's own installer.
# Remove it again with: omarchy webapp remove "Reel Studio"
set -euo pipefail

ROOT="$(cd "$(dirname "$(readlink -f "${BASH_SOURCE[0]}")")/.." && pwd)"
cd "$ROOT"
uv sync -q
uv run reelcut icon --out assets/icon.png >/dev/null
chmod +x bin/reel-studio
omarchy-webapp-install "Reel Studio" "http://127.0.0.1:8766/" "$ROOT/assets/icon.png" "$ROOT/bin/reel-studio"
echo "Installed. Open it from the launcher: SUPER + SPACE → Reel Studio"
```

Make both executable and draw the icon the window serves as its favicon:

```bash
chmod +x bin/reel-studio bin/install-omarchy-app
uv run reelcut icon
```

Expected: prints `/home/jp/reelcut-py/assets/icon.png`. Do not run `bin/install-omarchy-app` or `bin/reel-studio`.

- [ ] **Step 6: Run the tests**

Run: `uv run pytest tests/test_studio_launcher.py -q`
Expected: all PASS.
Run: `uv run pytest -q`
Expected: all PASS, slow tests included (they skip only when whisper-cli or a model is missing).

- [ ] **Step 7: Commit**

```bash
git add reelcut/studio/icon.py reelcut/studio/commands.py bin/reel-studio bin/install-omarchy-app assets/icon.png tests/test_studio_launcher.py
git commit -m "Reel Studio: launcher on port 8766, Omarchy installer script and the app icon" -m "Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```

---

## After the last task (coordinator)

- Install the window: `bin/install-omarchy-app`, then open Reel Studio from SUPER + SPACE.
- Keep `JPCodes44/reelcut-py` private: it holds the BlockFrame course files (`reelcut/workflows/blockframe/`).
