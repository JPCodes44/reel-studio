"""Number formatting shared by the filter graph and the subtitle file."""

import math


def num(value: float, decimals: int = 3) -> str:
    text = f"{value:.{decimals}f}"
    if "." in text:
        text = text.rstrip("0").rstrip(".")
    return "0" if text in ("-0", "") else text


def qround(x: float) -> int:
    """Round half away from zero, as Qt's qRound does (Python's round() rounds half to even)."""
    return math.floor(x + 0.5) if x >= 0 else -math.floor(-x + 0.5)


def even(value: float) -> int:
    rounded = math.ceil(value)
    return rounded + (rounded % 2)
