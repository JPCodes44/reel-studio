import json
import os

import pytest

from reelcut.core import projectfile
from reelcut.core.model import Clip, Project, ValidationError


def test_save_writes_relative_paths_and_load_restores_absolute(tmp_path):
    media = tmp_path / "media"
    media.mkdir()
    clip_path = str(media / "a.mp4")
    p = Project()
    p.clips.append(Clip(clip_path, out=2.0, source_duration=5.0))
    p.music.path = str(media / "song.m4a")
    target = tmp_path / "proj" / "my.reel"
    target.parent.mkdir()
    projectfile.save(p, target)
    data = json.loads(target.read_text())
    assert data["schema"] == 1
    assert data["tracks"][0]["items"][0]["path"] == os.path.join("..", "media", "a.mp4")
    assert data["music"]["path"] == os.path.join("..", "media", "song.m4a")
    loaded = projectfile.load(target)
    assert loaded.clips[0].path == clip_path
    assert loaded.music.path == str(media / "song.m4a")


def test_far_away_paths_stay_absolute(tmp_path):
    p = Project()
    p.clips.append(Clip("/opt/x/y/z/w/clip.mp4", out=1.0))
    deep = tmp_path / "a" / "b" / "c" / "d"
    deep.mkdir(parents=True)
    projectfile.save(p, deep / "p.reel")
    data = json.loads((deep / "p.reel").read_text())
    assert data["tracks"][0]["items"][0]["path"] == "/opt/x/y/z/w/clip.mp4"


def test_save_leaves_no_temp_files_and_refuses_invalid(tmp_path):
    p = Project()
    p.clips.append(Clip("/a.mp4", out=1.0))
    projectfile.save(p, tmp_path / "p.reel")
    assert sorted(os.listdir(tmp_path)) == ["p.reel"]
    p.clips[0].speed = 9.0
    with pytest.raises(ValidationError):
        projectfile.save(p, tmp_path / "p.reel")
    assert projectfile.load(tmp_path / "p.reel").clips[0].speed == 1.0


def test_old_cpp_files_get_a_helpful_error(tmp_path):
    old = tmp_path / "old.reel"
    old.write_text(json.dumps({"version": 1, "clips": [], "layers": []}))
    with pytest.raises(ValidationError, match="reelcut import"):
        projectfile.load(old)


def test_not_json(tmp_path):
    bad = tmp_path / "bad.reel"
    bad.write_text("{nope")
    with pytest.raises(ValidationError, match="not valid JSON"):
        projectfile.load(bad)


def test_non_utf8_file_is_a_validation_error(tmp_path):
    bad = tmp_path / "binary.reel"
    bad.write_bytes(b"\xff\xfe\x00")
    with pytest.raises(ValidationError, match="not valid JSON"):
        projectfile.load(bad)


def _umask():
    old = os.umask(0)
    os.umask(old)
    return old


def test_new_file_gets_the_umask_mode(tmp_path):
    target = tmp_path / "new.reel"
    projectfile.save(Project(), target)
    assert os.stat(target).st_mode & 0o777 == 0o666 & ~_umask()


def test_saving_over_a_file_keeps_its_mode(tmp_path):
    target = tmp_path / "shared.reel"
    projectfile.save(Project(), target)
    os.chmod(target, 0o640)
    projectfile.save(Project(), target)
    assert os.stat(target).st_mode & 0o777 == 0o640
