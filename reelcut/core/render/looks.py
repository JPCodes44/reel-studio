"""The filter library and the color wheels, each baked into a .cube 3D LUT.

Ports of the C++ app's src/filters.cpp and src/colorgrade.cpp, vectorized.
"""

from __future__ import annotations

import io
import math
from dataclasses import dataclass

import numpy as np

from .. import constants as C
from ..model import Grade, Wheel

_LUMA = np.array([0.2126, 0.7152, 0.0722])


@dataclass(frozen=True)
class FilterGrade:
    contrast: float = 0.0
    lift: tuple = (0.0, 0.0, 0.0)
    gamma: tuple = (1.0, 1.0, 1.0)
    gain: tuple = (1.0, 1.0, 1.0)
    shadow_tint: tuple = (0.0, 0.0, 0.0)
    highlight_tint: tuple = (0.0, 0.0, 0.0)
    saturation: float = 1.0
    mono: float = 0.0
    mono_tint: tuple = (1.0, 1.0, 1.0)
    fade: float = 0.0


FILTER_GRADES: dict[str, FilterGrade] = {
    "daylight": FilterGrade(gamma=(1.05, 1.05, 1.05), gain=(1.03, 1.03, 1.03), contrast=0.15, saturation=1.08),
    "golden-hour": FilterGrade(lift=(0.02, 0.01, 0), gamma=(1.04, 1.0, 0.94), gain=(1.06, 1.0, 0.88),
                               highlight_tint=(0.06, 0.03, -0.02), contrast=0.1, saturation=1.05),
    "harbor": FilterGrade(shadow_tint=(-0.05, 0.02, 0.06), highlight_tint=(0.06, 0.02, -0.04),
                          contrast=0.2, saturation=1.1),
    "faded-print": FilterGrade(lift=(0.02, 0.02, 0.03), gain=(0.97, 0.97, 0.95), fade=0.12,
                               saturation=0.75, contrast=-0.1),
    "silver": FilterGrade(mono=1.0, contrast=0.35),
    "charcoal": FilterGrade(mono=1.0, fade=0.1, contrast=-0.05),
    "sepia-ink": FilterGrade(mono=1.0, mono_tint=(1.08, 0.94, 0.74), contrast=0.1, fade=0.04),
    "night-city": FilterGrade(lift=(0, 0, 0.03), gamma=(0.95, 0.98, 1.08), gain=(1.0, 0.96, 1.04),
                              shadow_tint=(-0.02, 0, 0.08), highlight_tint=(0.05, -0.02, 0.04),
                              contrast=0.25, saturation=1.15),
    "mint": FilterGrade(lift=(0, 0.02, 0.01), gamma=(0.98, 1.04, 1.0), gain=(0.96, 1.02, 1.0),
                        highlight_tint=(-0.02, 0.03, 0.01), saturation=0.95),
    "rosewater": FilterGrade(lift=(0.02, 0.01, 0.02), gamma=(1.04, 1.0, 1.02), gain=(1.03, 0.98, 1.0),
                             highlight_tint=(0.05, 0, 0.03), fade=0.04, saturation=0.95),
    "desert": FilterGrade(lift=(0.02, 0.01, 0), gamma=(1.06, 1.0, 0.92), gain=(1.04, 0.98, 0.86),
                          contrast=0.15, saturation=0.9, shadow_tint=(0.03, 0.01, -0.02)),
    "arctic": FilterGrade(lift=(0, 0.01, 0.03), gamma=(0.96, 1.0, 1.06), gain=(0.94, 1.0, 1.06),
                          saturation=0.85, contrast=0.05, highlight_tint=(-0.03, 0, 0.04)),
    "moss": FilterGrade(lift=(0, 0.01, 0), gamma=(0.96, 1.05, 0.98), gain=(0.95, 1.0, 0.94),
                        shadow_tint=(-0.02, 0.03, 0), saturation=0.95, contrast=0.15),
    "copper": FilterGrade(lift=(0, 0.01, 0.02), gamma=(1.05, 1.0, 0.95), gain=(1.08, 0.98, 0.9),
                          shadow_tint=(-0.04, 0.02, 0.05), highlight_tint=(0.08, 0.03, -0.04),
                          contrast=0.3, saturation=1.0),
    "overcast": FilterGrade(contrast=-0.2, saturation=0.7, fade=0.05),
    "punch": FilterGrade(contrast=0.4, saturation=1.35),
    "lavender-haze": FilterGrade(lift=(0.03, 0.01, 0.04), gamma=(1.02, 0.98, 1.04), gain=(1.0, 0.96, 1.02),
                                 fade=0.08, highlight_tint=(0.03, -0.01, 0.05), saturation=0.9),
    "cross-process": FilterGrade(lift=(0, 0, 0.06), gamma=(0.92, 1.05, 1.15), gain=(1.04, 1.05, 0.88),
                                 contrast=0.3, saturation=1.2),
    "bleach-bypass": FilterGrade(contrast=0.45, saturation=0.45),
    "cozy": FilterGrade(lift=(0.01, 0.005, 0), gamma=(1.03, 1.0, 0.97), gain=(1.02, 0.99, 0.95),
                        fade=0.03, contrast=0.08, shadow_tint=(0.02, 0.01, 0)),
}


def _luma(c: np.ndarray) -> np.ndarray:
    return (c @ _LUMA)[:, None]


def _filter_grade(g: FilterGrade, rgb: np.ndarray) -> np.ndarray:
    x = rgb
    s = np.clip(x, 0, 1)
    s = s * s * (3 - 2 * s)
    c = np.clip(x + (s - x) * g.contrast * 2.0, 0, 1)
    lift, gamma, gain = np.array(g.lift), np.array(g.gamma), np.array(g.gain)
    y = np.clip(gain * (c + lift * (1 - c)), 0, 1)
    c = y ** (1.0 / np.where(gamma > 0.05, gamma, 0.05))
    l = _luma(c)
    c = c + np.array(g.shadow_tint) * (1 - l) ** 2 + np.array(g.highlight_tint) * l ** 2
    l2 = _luma(c)
    c = l2 + (c - l2) * g.saturation
    toned = l2 * np.array(g.mono_tint)
    c = c + (toned - c) * g.mono
    return g.fade + np.clip(c, 0, 1) * (1 - g.fade)


def filter_apply(look_id: str, rgb: np.ndarray, amount: float = 1.0) -> np.ndarray:
    graded = _filter_grade(FILTER_GRADES[look_id], rgb)
    return rgb + (graded - rgb) * min(max(amount, 0.0), 1.0)


def _hue_color(h: float) -> tuple[float, float, float]:
    h = ((h % 360.0) + 360.0) % 360.0 / 60.0
    x = 1.0 - abs(h % 2.0 - 1.0)
    return [(1, x, 0), (x, 1, 0), (0, 1, x), (0, x, 1), (x, 0, 1), (1, 0, x)][min(int(h), 5)]


def _balance(w: Wheel) -> np.ndarray:
    r = math.hypot(w.x, w.y)
    if r == 0.0:
        return np.zeros(3)
    # Red at the top of the wheel: angle 90 degrees is hue 0.
    c = np.array(_hue_color(90.0 - math.degrees(math.atan2(w.y, w.x))))
    return r * (c - c.mean())


def grade_apply(g: Grade, rgb: np.ndarray) -> np.ndarray:
    bl, bg, bn, bo = (_balance(w) for w in (g.lift, g.gamma, g.gain, g.offset))
    lift = 0.5 * g.lift.master + 0.35 * bl
    gexp = np.exp(-1.2 * (0.8 * g.gamma.master + 0.35 * bg))
    gain = 1.0 + g.gain.master + 0.5 * bn
    off = 0.25 * g.offset.master + 0.2 * bo
    wb = np.array([1.0 + 0.2 * g.temperature, 1.0 - 0.2 * g.tint, 1.0 - 0.2 * g.temperature])
    x = rgb * wb + off
    x = lift + x * (1.0 - lift)
    x = x * gain
    x = np.maximum(x, 0.0) ** gexp
    v = (x - g.pivot) * g.contrast + g.pivot
    hue = math.radians(g.hue)
    if hue != 0.0:
        k, cs, sn = 1 / math.sqrt(3), math.cos(hue), math.sin(hue)
        dot = v.sum(axis=1, keepdims=True) * k
        cross = k * np.stack([v[:, 2] - v[:, 1], v[:, 0] - v[:, 2], v[:, 1] - v[:, 0]], axis=1)
        v = v * cs + cross * sn + k * dot * (1 - cs)
    y = _luma(v)
    return np.clip(y + (v - y) * g.saturation, 0.0, 1.0)


def _grid(size: int) -> np.ndarray:
    v = np.arange(size) / (size - 1)
    b, g, r = np.meshgrid(v, v, v, indexing="ij")
    return np.stack([r.ravel(), g.ravel(), b.ravel()], axis=1)


def _cube(title: str, values: np.ndarray, size: int) -> str:
    out = io.StringIO()
    out.write(f'TITLE "{title}"\nLUT_3D_SIZE {size}\n')
    np.savetxt(out, values, fmt="%.6f")
    return out.getvalue()


def filter_cube(look_id: str, amount: float, size: int = 33) -> str:
    return _cube(f"Reelcut {C.FILTERS[look_id]}", filter_apply(look_id, _grid(size), amount), size)


def grade_cube(grade: Grade, size: int = 33) -> str:
    return _cube("Reelcut color wheels", grade_apply(grade, _grid(size)), size)
