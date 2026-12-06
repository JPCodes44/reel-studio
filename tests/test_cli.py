import json
import subprocess

import pytest

from reelcut import __version__
from reelcut.cli import main


def test_version_flag(capsys):
    assert main(["--version"]) == 0
    assert capsys.readouterr().out.strip() == f"reelcut {__version__}"


def test_console_script_installed():
    out = subprocess.run(["uv", "run", "reelcut", "--version"], capture_output=True, text=True, check=True)
    assert out.stdout.strip() == f"reelcut {__version__}"


from reelcut.core import projectfile  # noqa: E402


def test_new_and_probe(media, tmp_path, capsys):
    reel = tmp_path / "p.reel"
    assert main(["new", str(reel), media["landscape"], media["photo"]]) == 0
    p = projectfile.load(reel)
    assert len(p.clips) == 2 and p.clips[1].still
    assert main(["probe", media["landscape"]]) == 0
    assert '"width": 1280' in capsys.readouterr().out


def test_export_errors_are_reported_as_json(tmp_path, capsys):
    reel = tmp_path / "empty.reel"
    from reelcut.core.model import Project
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
