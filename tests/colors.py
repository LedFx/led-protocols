"""Frames to send, and the levels that have to go out for them."""

from collections.abc import Callable
from typing import Protocol, TypeVar, cast, get_args

import numpy as np
from numpy.typing import NDArray

from led_protocols._sender import (
    ColorOrder,
    Sender,
    WhiteMode,
    Wire,
    _on_wire,
    _Output,
)
from led_protocols.frames import Frame

ORDERS: tuple[ColorOrder, ...] = get_args(ColorOrder)
WHITES = ("None", "Zero", "Brighter", "Accurate")
# How the senders with the new names call them.
WHITE_MODES: dict[str, WhiteMode | None] = {
    "None": None,
    "Zero": "zero",
    "Brighter": "brighter",
    "Accurate": "accurate",
}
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


class Clock:
    """The time of a test, in seconds."""

    now = 1000.0

    def __call__(self) -> float:
        return self.now


class Engine(Protocol):
    def captures(self) -> list[tuple[bytes, str]]: ...


class Captures(Protocol):
    """A test sender with mode="capture"."""

    @property
    def _engine(self) -> Engine: ...


S = TypeVar("S", bound=_Output)


# The time of the senders that captured() makes.
CLOCK = Clock()


def captured(make: Callable[[], S], wire: Wire | None = None) -> S:
    """A sender that keeps its datagrams, or does with them what the wire says."""
    with _on_wire(wire or Wire(mode="capture", clock=CLOCK)):
        return make()


def send_at(sender: Sender, frame: Frame, now: float) -> bool:
    """Send with a sender of captured(), at a time in seconds."""
    CLOCK.now = now
    return sender.send(frame)


def service_at(sender: _Output, now: float) -> None:
    """The same for service()."""
    CLOCK.now = now
    sender.service()


def sent(sender: Captures | _Output) -> list[bytes]:
    """All datagrams of a test sender so far."""
    engine = cast(Captures, sender)._engine
    return [packet for packet, _ in engine.captures()]
