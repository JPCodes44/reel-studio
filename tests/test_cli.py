import subprocess

from reelcut import __version__
from reelcut.cli import main


def test_version_flag(capsys):
    assert main(["--version"]) == 0
    assert capsys.readouterr().out.strip() == f"reelcut {__version__}"


def test_console_script_installed():
    out = subprocess.run(["uv", "run", "reelcut", "--version"], capture_output=True, text=True, check=True)
    assert out.stdout.strip() == f"reelcut {__version__}"
