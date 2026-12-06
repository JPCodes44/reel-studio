import re

from reelcut.core import constants as C
from reelcut.core.ids import new_id


def test_tables_match_the_cpp_app():
    assert len(C.TRANSITIONS) == 15
    assert C.TRANSITIONS["dip-black"] == ("Dip to Black", "fadeblack")
    assert len(C.EFFECTS) == 13
    assert len(C.BODY_EFFECTS) == 5
    assert len(C.FILTERS) == 20
    assert (C.WIDTH, C.HEIGHT) == (1080, 1920)
    assert C.FPS_CHOICES == (30, 60)


def test_new_id_format_and_uniqueness():
    ids = {new_id("clip") for _ in range(2000)}
    assert len(ids) == 2000
    assert all(re.fullmatch(r"clip_[0-9a-f]{8}", i) for i in ids)
