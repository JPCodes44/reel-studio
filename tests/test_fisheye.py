import math
import subprocess
import sys

import numpy as np
import pytest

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


def bbox(img, threshold=128):
    ys, xs = np.nonzero(alpha(img) > threshold)
    return xs.min(), ys.min(), xs.max(), ys.max()


def plain(**kw):
    return fisheye.render(Text(text=kw.pop("text", "BEND"), style="fisheye", no_shadow=True, bulge=kw.pop("bulge", 0.0), **kw))


def test_bulge_magnifies_the_center_of_the_text():
    # The lens reads nearer the centre (scale < 1), so the centre is enlarged: the text grows with bulge.
    flat, bent = bbox(plain(text="MMMM", bulge=0.0), 8), bbox(plain(text="MMMM", bulge=1.0), 8)
    assert bent[2] - bent[0] > flat[2] - flat[0] and bent[3] - bent[1] > flat[3] - flat[1]


def test_bilinear_matches_a_hand_computed_sample():
    img = np.zeros((2, 2, 4), dtype=np.float32)
    img[0, 0], img[0, 1], img[1, 0], img[1, 1] = 0, 100, 200, 300
    got = fisheye._bilinear(img, np.array([[0.25]], np.float32), np.array([[0.5]], np.float32))
    # 0.75*0.5*0 + 0.25*0.5*100 + 0.75*0.5*200 + 0.25*0.5*300 = 125
    assert abs(got[0, 0, 0] - 125) < 1e-3
    out = fisheye._bilinear(img, np.array([[-5.0]], np.float32), np.array([[0.0]], np.float32))
    assert out.max() == 0


def test_lens_pins_the_mapping_scale_1_minus_k_times_1_minus_r2():
    # A tall bar ("I") centred on the lens: on the centre row dy = 0, so an output pixel at normalised x reads
    # the flat text at x * (1 - k(1 - x^2)) with k = MAX_BULGE * bulge. Solve that for the bar's bent edge.
    from reelcut.core.render import fonts

    size = 300
    font = fonts.load("Liberation Serif", False, False, size)
    block_w = math.ceil(fonts.text_width(font, "I"))
    w = math.ceil(block_w * fisheye.PADDING)
    half_w = w / 2
    row = 960

    def edge(img):
        cols = np.nonzero(alpha(img)[row] > 128)[0]
        return (cols.max() + 1 - cols.min()) / 2

    flat_half = edge(plain(text="I", size=size, y=0.5, bulge=0.0))
    a = flat_half / half_w
    for bulge in (1.0, 0.5):
        k = 0.6 * bulge  # the old app's value, hard-coded on purpose
        lo, hi = 0.0, 1.0
        for _ in range(60):
            mid = (lo + hi) / 2
            lo, hi = (mid, hi) if mid * (1 - k * (1 - mid * mid)) < a else (lo, mid)
        expected = lo * half_w
        assert abs(edge(plain(text="I", size=size, y=0.5, bulge=bulge)) - expected) < 2.0
    # and the bar really is wider than unbent by a margin a smaller MAX_BULGE would not reach
    assert expected > flat_half


def test_shadow_falls_down_and_right_and_no_shadow_removes_it():
    kw = dict(text="BEND", style="fisheye", bulge=0.0, shadow="#000000FF", shadow_distance=30, fill="#FFFFFFFF")
    lit = fisheye.render(Text(**kw))
    bare = fisheye.render(Text(**kw, no_shadow=True))
    lx0, ly0, lx1, ly1 = bbox(lit, 4)
    bx0, by0, bx1, by1 = bbox(bare, 4)
    assert ly1 - by1 > by0 - ly0 and lx1 - bx1 > bx0 - lx0
    assert ly1 > by1 + 10
    rgb = np.asarray(lit)
    shadow_only = (alpha(lit) > 100) & (alpha(bare) == 0)
    assert shadow_only.any() and rgb[shadow_only][:, :3].max() < 40


def test_outline_and_thickness_add_opaque_area():
    base = (alpha(plain()) > 128).sum()
    outlined = (alpha(plain(outline_width=6.0)) > 128).sum()
    thick = (alpha(plain(thickness=8.0)) > 128).sum()
    assert outlined > base and thick > base


def test_long_text_wraps_within_94_percent_of_the_frame():
    one = bbox(plain(text="WORD", size=120))
    many = bbox(plain(text="WORD " * 12, size=120))
    assert many[3] - many[1] > 1.8 * (one[3] - one[1])
    assert many[2] - many[0] <= 0.94 * 1080 + 2


def test_alignment_moves_lines_inside_the_block():
    left = bbox(plain(text="WIDE LINE\nI", size=100, align="left"))
    right = bbox(plain(text="WIDE LINE\nI", size=100, align="right"))
    assert left != right
    # the short last line hugs the left edge for left and the right edge for right
    def last_line_x(img):
        a = alpha(img)[bbox(img)[3] - 20:bbox(img)[3]] > 128
        return np.nonzero(a.any(axis=0))[0].mean()
    assert last_line_x(plain(text="WIDE LINE\nI", size=100, align="left")) < last_line_x(
        plain(text="WIDE LINE\nI", size=100, align="right")) - 100


def test_letter_spacing_widens_the_text():
    tight = bbox(plain(text="SPACE"))
    loose = bbox(plain(text="SPACE", letter_spacing=30.0))
    assert (loose[2] - loose[0]) > (tight[2] - tight[0]) + 80


def test_oversize_text_raises_instead_of_vanishing():
    with pytest.raises(fisheye.FisheyeError, match="too large"):
        fisheye.render(Text(text="WWWW WWWW WWWW WWWW", style="fisheye", size=1000))
    with pytest.raises(fisheye.FisheyeError):
        fisheye.render(Text(text=" ".join(["WORD"] * 16), style="fisheye", size=200))


def test_large_text_bends_in_bounded_memory():
    # Size 200, 12 words peaked at 4.1 GB (tracemalloc) / 4.3 GB RSS before; now about 80 MB / 380 MB.
    # In a fresh process so ru_maxrss belongs to this render alone.
    code = """
import resource, tracemalloc
import numpy as np
from reelcut.core.model import Text
from reelcut.core.render import fisheye
tracemalloc.start()
img = fisheye.render(Text(text=" ".join(["WORD"] * 12), style="fisheye", size=200))
print(tracemalloc.get_traced_memory()[1], resource.getrusage(resource.RUSAGE_SELF).ru_maxrss * 1024,
      int(np.asarray(img)[..., 3].max()))
"""
    out = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=True, timeout=60)
    traced, rss, opaque = map(int, out.stdout.split())
    assert opaque == 255
    assert traced < 200e6
    assert rss < 500e6

