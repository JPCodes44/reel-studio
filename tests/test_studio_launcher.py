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
