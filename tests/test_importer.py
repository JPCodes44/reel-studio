import json
import os
from pathlib import Path

import pytest

from reelcut.core import projectfile
from reelcut.core.importer import convert_old, import_file

OLD = {
    "version": 1,
    "clips": [
        {"path": "a.mp4", "in": 0, "out": 3, "speed": 1, "zoom": 1, "panX": 0, "panY": 0, "width": 1920,
         "height": 1080, "audio": True, "sourceDuration": 10, "still": False, "motion": "none",
         "transition": "dissolve", "transitionSeconds": 0.5, "body": "", "bodyAmount": 0.8},
        {"path": "p.png", "in": 0, "out": 2.5, "speed": 1, "still": True, "audio": True, "motion": "zoom-in",
         "sourceDuration": 30, "width": 1200, "height": 1600, "grade": {"contrast": 1.4}},
    ],
    "layers": [
        {"path": "c.mp4", "in": 0, "out": 2, "sourceDuration": 5, "start": 1, "scale": 0.5, "x": 0.3, "y": 0.3,
         "row": 1, "transition": "dissolve"},
        {"path": "c.mp4", "in": 0, "out": 2, "sourceDuration": 5, "start": 0, "scale": 1.5, "x": 0.5, "y": 0.5, "row": 0},
    ],
    "music": {"path": "", "volume": 0.35, "offset": 0, "duck": True},
    "overlays": [
        {"text": "Hook", "start": 0, "end": 2, "x": 0.5, "y": 1.3, "size": 300, "animation": "pop",
         "style": "plain", "fill": "#ffff0000", "font": "", "bold": -1, "outlineWidth": -1,
         "shadowDistance": 4, "letterSpacing": 5, "align": "left"},
    ],
    "effects": [{"kind": "shake", "start": 1, "end": 2, "intensity": 0.6, "speed": 0.5},
                {"kind": "future-thing", "start": 0, "end": 1}],
    "words": [{"text": "hi", "start": 0.1, "end": 0.4}],
    "captionStyle": "pop", "captionX": 0.5, "captionY": 0.7, "captionAuto": False, "captionScale": 3,
    "look": {"exposure": 0.1, "contrast": 0, "saturation": 0, "temperature": 0, "lut": "", "filter": "mint",
             "filterAmount": 0.5, "grade": {"lift": {"x": 0.9, "y": 0.9, "master": 0}}},
    "platform": "tiktok",
    "post": {"caption": "cap", "hashtags": "#a"},
}


def test_convert_maps_everything_and_validates(tmp_path):
    p = convert_old(OLD, tmp_path)
    p.validate()
    a, photo = p.clips
    assert a.path == str(tmp_path / "a.mp4") and a.transition == "dissolve"
    assert photo.still and photo.audio is False and photo.grade.contrast == 1.4
    assert [len(t.items) for t in p.tracks] == [2, 1, 1]
    row0, row1 = p.tracks[1].items[0], p.tracks[2].items[0]
    assert row0.place.scale == 1.0 and row1.place.start == 1.0 and row1.transition is None
    text = p.texts[0]
    assert (text.y, text.size, text.fill, text.letter_spacing, text.align) == (1.0, 200, "#FF0000FF", 5.0, "left")
    assert text.bold is None and text.outline_width is None and text.shadow_distance == 4.0
    assert [e.kind for e in p.effects] == ["shake"]
    assert p.captions.style == "pop" and p.captions.scale == 2.0 and p.captions.auto is False
    assert p.look.filter == "mint" and p.music.path is None
    assert abs(p.look.grade.lift.x ** 2 + p.look.grade.lift.y ** 2 - 1.0) < 1e-9
    assert p.post.platform == "tiktok" and p.post.caption == "cap"


def test_import_file_writes_new_and_keeps_old(tmp_path):
    old = tmp_path / "my.reel"
    old.write_text(json.dumps(OLD))
    before = old.read_text()
    new = import_file(old)
    assert new == tmp_path / "my.v2.reel"
    assert old.read_text() == before
    assert projectfile.load(new).clips[0].path == str(tmp_path / "a.mp4")
    with pytest.raises(FileExistsError):
        import_file(old)
    import_file(old, force=True)


def test_real_projects_convert(tmp_path):
    found = [p for p in Path.home().joinpath("Videos").rglob("*.reel")][:30] if Path.home().joinpath("Videos").exists() else []
    if not found:
        pytest.skip("no old projects on this machine")
    for path in found:
        data = json.loads(path.read_text())
        if not projectfile.is_old_format(data):
            continue
        convert_old(data, path.parent).validate()


def _caps(tmp_path, **extra):
    return convert_old({"version": 1, **extra}, tmp_path).captions


def test_caption_auto_derived_like_cpp(tmp_path):
    c = _caps(tmp_path, captionY=0.68)  # captionX defaults to 0.458: never "unmoved"
    assert c.auto is False and (c.x, c.y) == (pytest.approx(0.458, abs=1e-3), 0.68)
    c = _caps(tmp_path, captionX=0.5, captionY=0.68, platform="facebook")
    assert c.auto is True
    assert (c.x, c.y) == (pytest.approx((65 + 960) / 2 / 1080), pytest.approx((1250 - 190) / 1920))
    c = _caps(tmp_path, captionAuto=True, captionX=0.1, captionY=0.1, platform="tiktok")
    assert c.auto is True
    assert (c.x, c.y) == (pytest.approx((40 + 930) / 2 / 1080), pytest.approx((1440 - 190) / 1920))
    c = _caps(tmp_path, captionAuto=False, captionX=0.1, captionY=0.2)
    assert (c.auto, c.x, c.y) == (False, 0.1, 0.2)


def test_import_file_never_overwrites_old(tmp_path):
    old = tmp_path / "my.reel"
    old.write_text(json.dumps(OLD))
    before = old.read_text()
    link = tmp_path / "link.reel"
    link.symlink_to(old)
    for target in (old, link):
        with pytest.raises(ValueError):
            import_file(old, target, force=True)
    assert old.read_text() == before


def test_relative_base_dir_still_gives_absolute_paths(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    p = convert_old({"version": 1, "clips": [{"path": "a.mp4", "in": 0, "out": 2}], "music": {"path": "s.m4a"}},
                    "sub")
    p.validate()
    assert p.clips[0].path == str(tmp_path / "sub" / "a.mp4") and p.music.path == str(tmp_path / "sub" / "s.m4a")
