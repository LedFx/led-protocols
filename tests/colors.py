"""Frames to send, and the levels that have to go out for them."""

from typing import Protocol

import numpy as np
from numpy.typing import NDArray

ORDERS = ("RGB", "RBG", "GRB", "GBR", "BRG", "BGR")
WHITES = ("None", "Zero", "Brighter", "Accurate")
DTYPES = ("uint8", "float32", "float64", "int16", "float16", "longdouble")


def expected(frame: NDArray[np.generic], order: str, white: str) -> bytes:
    """What goes out, one LED at a time, from the levels as whole numbers."""
    sent = bytearray()
    for led in frame:
        levels: dict[str, int] = {n: int(v) for n, v in zip("RGB", led, strict=True)}
        least = min(levels.values())
        taken = least if white == "Accurate" else 0
        sent += bytes(levels[name] - taken for name in order)
        if white != "None":
            sent.append(0 if white == "Zero" else least)
    return bytes(sent)


def shown(
    frame: NDArray[np.generic], order: str = "RGB", white: str = "None"
) -> list[tuple[int, ...]]:
    """The same for a light that has red, green, blue and white LEDs, one by one."""
    levels = expected(frame, order, white)
    if white == "None":
        return [(*levels[i : i + 3], 0) for i in range(0, len(levels), 3)]
    return [tuple(levels[i : i + 4]) for i in range(0, len(levels), 4)]


def frame_of(pixels: int, dtype: str, first: int = 0) -> NDArray[np.generic]:
    levels = (np.arange(pixels * 3).reshape(pixels, 3) + first) * 71 % 256
    if dtype not in ("uint8", "int16"):
        levels = levels + 0.75
    return levels.astype(dtype)


class Engine(Protocol):
    def captures(self) -> list[tuple[bytes, str]]: ...


class Captures(Protocol):
    """A test sender with mode="capture"."""

    @property
    def _engine(self) -> Engine: ...


def sent(sender: Captures) -> list[bytes]:
    """All datagrams of a test sender so far."""
    return [packet for packet, _ in sender._engine.captures()]
