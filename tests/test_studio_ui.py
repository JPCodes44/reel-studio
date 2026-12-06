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
