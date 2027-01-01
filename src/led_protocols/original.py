"""What keeps the values of a frame, for a comparison with the next one."""

import numpy as np

from led_protocols._validation import _levels
from led_protocols.frames import Frame


def original(frame: Frame, count: int) -> tuple[Frame, int]:
    """The frame as the engines take it, and its kind: see _levels()."""
    if isinstance(frame, (bytes, bytearray, memoryview)):
        view = memoryview(frame)
        if not view.c_contiguous or view.format != "B" or view.nbytes != count:
            raise ValueError("frame must contain configured unsigned byte channels")
        return frame, 0
    if not isinstance(frame, np.ndarray):
        raise TypeError("frame must be an ndarray or byte buffer")
    if frame.shape != (count // 3, 3):
        raise ValueError("frame must have configured RGB shape")
    return _levels(frame)
