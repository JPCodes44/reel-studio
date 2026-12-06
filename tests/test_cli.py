import json
import subprocess
from pathlib import Path

import pytest

from reelcut import __version__
from reelcut import cli
from reelcut.cli import main
from reelcut.core import projectfile
from reelcut.core.model import Project
from reelcut.export import ExportResult


def test_version_flag(capsys):
    assert main(["--version"]) == 0
    assert capsys.readouterr().out.strip() == f"reelcut {__version__}"


def test_console_script_installed():
    repo = Path(__file__).resolve().parent.parent  # so it works when pytest runs from outside the repo
    out = subprocess.run(["uv", "run", "reelcut", "--version"], capture_output=True, text=True, check=True, cwd=repo,
                         timeout=60)
    assert out.stdout.strip() == f"reelcut {__version__}"


def test_new_refuses_to_overwrite_without_force(media, tmp_path, capsys):
    reel = tmp_path / "p.reel"
    reel.write_text("my precious project")
    assert main(["new", str(reel), media["landscape"]]) == 1
    assert "already exists" in capsys.readouterr().err
    assert reel.read_text() == "my precious project"
    assert main(["new", "--force", str(reel), media["landscape"]]) == 0
    assert len(projectfile.load(reel).clips) == 1


def test_new_and_probe(media, tmp_path, capsys):
    reel = tmp_path / "p.reel"
    assert main(["new", str(reel), media["landscape"], media["photo"]]) == 0
    p = projectfile.load(reel)
    assert len(p.clips) == 2 and p.clips[1].still
    assert main(["probe", media["landscape"]]) == 0
    assert '"width": 1280' in capsys.readouterr().out


def test_export_errors_are_reported_as_json(tmp_path, capsys):
    reel = tmp_path / "empty.reel"
    projectfile.save(Project(), reel)
    assert main(["export", str(reel), str(tmp_path / "o.mp4"), "--json"]) == 1
    line = json.loads(capsys.readouterr().out.strip().splitlines()[-1])
    assert line == {"ok": False, "error": "The project has no clips."}


def test_import_command(tmp_path):
    old = tmp_path / "old.reel"
    old.write_text(json.dumps({"version": 1, "clips": [], "layers": []}))
    assert main(["import", str(old)]) == 0
    assert (tmp_path / "old.v2.reel").exists()
    assert main(["import", str(old)]) == 1


def test_failures_are_exit_1_never_tracebacks(tmp_path, capsys):
    old = tmp_path / "old.reel"
    old.write_text(json.dumps({"version": 1, "clips": [], "layers": []}))
    assert main(["import", str(old), str(old), "--force"]) == 1  # would overwrite the old file
    assert main(["probe", str(tmp_path / "nope.mp4")]) == 1
    assert main(["export", str(tmp_path / "missing.reel"), str(tmp_path / "o.mp4"), "--json"]) == 1
    assert main(["new", str(tmp_path / "x.reel"), str(tmp_path / "nope.mp4")]) == 1
    err = capsys.readouterr().err
    assert err.count("reelcut: ") == 4 and "Traceback" not in err


@pytest.mark.slow
def test_export_command(media, tmp_path, capsys):
    reel = tmp_path / "p.reel"
    main(["new", str(reel), media["portrait"]])
    capsys.readouterr()
    assert main(["export", str(reel), str(tmp_path / "o.mp4"), "--json"]) == 0
    line = json.loads(capsys.readouterr().out.strip())
    assert line["ok"] and line["duration"] == pytest.approx(4.0, abs=0.05)
    assert main(["frame", str(reel), "1", str(tmp_path / "f.png")]) == 0
    assert (tmp_path / "f.png").stat().st_size > 1000


def _empty_reel(tmp_path):
    reel = tmp_path / "e.reel"
    projectfile.save(Project(), reel)
    return reel


def test_cpu_flag_uses_only_libx264(tmp_path, monkeypatch):
    seen = {}

    def fake(project, output, **kw):
        seen.update(kw)
        return ExportResult(str(output), "libx264", 1.0, [])

    monkeypatch.setattr(cli, "export", fake)
    assert main(["export", str(_empty_reel(tmp_path)), str(tmp_path / "o.mp4"), "--cpu"]) == 0
    assert seen["encoders"] == ("libx264",)


def test_json_has_exactly_one_line_on_failures(tmp_path, capsys):
    reel = _empty_reel(tmp_path)
    for argv in (["export", str(reel), str(tmp_path / "o.mp4"), "--json"],
                 ["export", str(reel), "--json", "--bogus"]):
        assert main(argv) == 1
        out, err = capsys.readouterr()
        assert json.loads(out)["ok"] is False and len(out.strip().splitlines()) == 1
        assert err.startswith("reelcut: ")


@pytest.mark.parametrize("exc", [RuntimeError("no font"), subprocess.TimeoutExpired("fc-match", 10)])
def test_unexpected_errors_are_reported(tmp_path, monkeypatch, capsys, exc):
    def boom(*a, **k):
        raise exc

    monkeypatch.setattr(cli, "export", boom)
    assert main(["export", str(_empty_reel(tmp_path)), str(tmp_path / "o.mp4"), "--json"]) == 1
    out, err = capsys.readouterr()
    assert json.loads(out)["ok"] is False and "reelcut:" in err and "Traceback" not in err


def test_font_failure_becomes_export_error(media, tmp_path, monkeypatch, capsys):
    from reelcut import export as export_mod
    from reelcut.core.render import fonts
    reel = tmp_path / "p.reel"
    main(["new", str(reel), media["photo"]])

    def no_font(*a, **k):
        raise fonts.FontError("fontconfig (fc-match) took too long")

    monkeypatch.setattr(export_mod, "prepare", no_font)
    for argv in (["export", str(reel), str(tmp_path / "o.mp4"), "--json"], ["frame", str(reel), "0", str(tmp_path / "f.png")]):
        assert main(argv) == 1
    err = capsys.readouterr().err
    assert err.count("reelcut: ") == 2 and "took too long" in err and "Traceback" not in err


@pytest.mark.parametrize("exc", [FileNotFoundError(), subprocess.TimeoutExpired("fc-match", 10)])
def test_fc_match_failures_are_font_errors(monkeypatch, exc):
    from reelcut.core.render import fonts

    def boom(*a, **k):
        raise exc

    fonts.font_file.cache_clear()
    monkeypatch.setattr(fonts.subprocess, "run", boom)
    with pytest.raises(fonts.FontError):
        fonts.font_file("Nope")
    fonts.font_file.cache_clear()


def test_bad_frame_arguments_exit_1(tmp_path, capsys):
    reel = _empty_reel(tmp_path)
    assert main(["frame", str(reel), "abc", str(tmp_path / "o.png")]) == 1
    assert main(["frame", str(reel), "1", str(tmp_path / "o.png"), "--width", "0"]) == 1
    assert main(["frame", str(reel), "-1", str(tmp_path / "o.png")]) == 1
    assert capsys.readouterr().err.count("reelcut: ") == 3
    assert main(["--version"]) == 0
