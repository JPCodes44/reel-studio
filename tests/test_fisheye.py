import numpy as np

from reelcut.core.model import Text
from reelcut.core.render import fisheye


def alpha(img):
    return np.asarray(img)[..., 3]


def test_renders_a_full_frame_with_text_around_its_center():
    img = fisheye.render(Text(text="BIG BEND", style="fisheye", x=0.5, y=0.3))
    assert img.size == (1080, 1920) and img.mode == "RGBA"
    a = alpha(img)
    assert a[0, 0] == 0 and a[-1, -1] == 0
    ys, xs = np.nonzero(a > 128)
    assert abs(xs.mean() - 540) < 60
    assert abs(ys.mean() - 576) < 60


def test_bulge_changes_the_picture_and_empty_text_is_blank():
    flat = alpha(fisheye.render(Text(text="BEND", style="fisheye", bulge=0.0)))
    bent = alpha(fisheye.render(Text(text="BEND", style="fisheye", bulge=1.0)))
    assert (flat != bent).any()
    assert alpha(fisheye.render(Text(text="  ", style="fisheye"))).max() == 0


def test_box_is_drawn_behind_the_text():
    img = fisheye.render(Text(text="BOX", style="fisheye", box="#FF0000FF", y=0.5, bulge=0.0))
    px = np.asarray(img)
    ys, xs = np.nonzero(px[..., 3] > 250)
    red = px[ys, xs]
    assert ((red[:, 0] > 200) & (red[:, 1] < 60)).sum() > 1000
