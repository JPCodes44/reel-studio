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
