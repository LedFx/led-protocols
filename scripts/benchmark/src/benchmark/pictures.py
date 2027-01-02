"""The frames that are sent. Any two have hardly an equal LED, so each says which it is."""

import functools

import numpy as np
from numpy.typing import NDArray

Frame = NDArray[np.uint8]
Given = Frame | NDArray[np.float32]


@functools.lru_cache(maxsize=512)
def picture(leds: int, number: int) -> Frame:
    generator = np.random.default_rng([leds, number])
    frame = generator.integers(0, 256, (leds, 3), dtype=np.uint8)
    frame.setflags(write=False)
    return frame


def given(leds: int, number: int, floats: bool) -> Given:
    """The picture as a sender gets it. As float32 its levels lie between whole numbers,
    and a light still has to show the picture."""
    frame = picture(leds, number)
    if not floats:
        return frame
    levels = np.minimum(frame.astype(np.float32) + np.float32(0.25), np.float32(255))
    levels.setflags(write=False)
    return levels
