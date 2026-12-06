import numpy as np
import pytest

from reelcut.core import constants as C
from reelcut.core.model import Grade, Wheel
from reelcut.core.render import looks


def cube_values(text):
    lines = text.strip().splitlines()
    assert lines[0].startswith("TITLE ")
    assert lines[1] == "LUT_3D_SIZE 33"
    return np.array([[float(v) for v in line.split()] for line in lines[2:]])


def test_every_filter_id_has_a_grade():
    assert set(looks.FILTER_GRADES) == set(C.FILTERS)


def test_neutral_grade_cube_is_identity_and_red_runs_fastest():
    values = cube_values(looks.grade_cube(Grade()))
    assert values.shape == (33 ** 3, 3)
    assert values[1] == pytest.approx([1 / 32, 0, 0])
    assert values[33] == pytest.approx([0, 1 / 32, 0])
    assert values[33 * 33] == pytest.approx([0, 0, 1 / 32])
    assert values[-1] == pytest.approx([1, 1, 1])


def test_filter_amount_zero_is_identity():
    values = cube_values(looks.filter_cube("punch", 0.0))
    grid = cube_values(looks.grade_cube(Grade()))
    assert np.allclose(values, grid, atol=1e-6)


def test_mono_filters_are_grey():
    out = looks.filter_apply("silver", np.array([[0.9, 0.2, 0.1], [0.1, 0.5, 0.8]]))
    assert np.allclose(out[:, 0], out[:, 1]) and np.allclose(out[:, 1], out[:, 2])


def test_warm_wheel_pushes_red_up_and_blue_down():
    g = Grade(temperature=1.0)
    r, _, b = looks.grade_apply(g, np.array([[0.5, 0.5, 0.5]]))[0]
    assert r > 0.5 > b


def test_lift_wheel_balance_matches_the_cpp_hue_wheel():
    # Puck straight up is red in the C++ app (angle 90 degrees = hue 0).
    g = Grade(lift=Wheel(x=0.0, y=1.0))
    r, gr, b = looks.grade_apply(g, np.array([[0.2, 0.2, 0.2]]))[0]
    assert r > gr and r > b
