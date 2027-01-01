"""Owned vendor frames; serial, SDK and encrypted sessions stay with callers.

RGB ndarrays have shape (N, 3). Unsigned byte buffers contain packed RGB.
Wrapping protocols truncate finite floats in [-2**31, 2**31) modulo 256;
finite floats outside that domain become zero. Nonfinite levels are rejected.
Hue instead preserves int-then-byte range checks and exception precedence.
Nanoleaf animData clamps finite levels to 0..255 then truncates, as
NanoleafSender does.
Callers must not mutate input until encoding returns.
"""

from dataclasses import dataclass
from typing import Literal, cast

import numpy as np
from numpy.typing import NDArray

from led_protocols import _native
from led_protocols._validation import (
    YeelightMethod,
    _color,
    _hue_layout,
    _integer,
    _wrapped,
    _yeelight_method,
)
from led_protocols.frames import Frame

Policy = Literal["wrap", "strict", "clip"]


def _rgb(frame: Frame, limit: int, policy: Policy) -> tuple[Frame, int, int]:
    return _pixels(frame, 3, limit, policy)


def _pixels(
    frame: Frame, channels: int, limit: int, policy: Policy
) -> tuple[Frame, int, int]:
    """The frame as the engines take it, its numeric kind and its pixel count."""
    common = _native.common_pixels(frame, channels, limit)
    if common is not None:
        return frame, *common
    if isinstance(frame, (bytes, bytearray, memoryview)):
        view = memoryview(frame)
        if not view.c_contiguous or view.format != "B" or view.itemsize != 1:
            raise ValueError("expected contiguous unsigned bytes")
        count, tail = divmod(view.nbytes, channels)
        if tail or not 1 <= count <= limit:
            raise ValueError("invalid pixel count")
        return frame, 0, count
    if not isinstance(frame, np.ndarray):
        raise TypeError("expected pixel ndarray or unsigned byte buffer")
    if frame.ndim != 2 or frame.shape[1] != channels or not 1 <= len(frame) <= limit:
        raise ValueError(f"expected representable pixel shape (N, {channels})")
    dtype = frame.dtype
    if dtype.kind not in "buif":
        raise ValueError("unsupported channel dtype")
    if dtype.isnative and dtype.char in "Bfd":
        normalized = (
            frame
            if frame.flags.c_contiguous and frame.flags.aligned
            else np.require(frame, requirements=["C", "A"])
        )
        return normalized, {"B": 0, "f": 1, "d": 2}[dtype.char], len(frame)
    numeric = cast(NDArray[np.number | np.bool_], frame)
    finite = np.isfinite(numeric)
    if not finite.all():
        if policy == "strict":
            # Historical Hue first converts every channel with int(), before
            # appending any channel bytes. A later nonfinite value therefore
            # takes precedence over an earlier finite out-of-range value.
            int(numeric.ravel()[np.flatnonzero(~finite)[0]])
        raise ValueError("nonfinite channel level")
    if policy == "strict":
        valid = (
            ((numeric > -1) & (numeric < 256))
            if dtype.kind == "f"
            else ((numeric >= 0) & (numeric <= 255))
        )
        if not valid.all():
            raise ValueError("channel outside byte range")
    elif policy == "clip":
        frame = np.clip(frame, 0, 255)
    elif dtype.kind == "f":
        frame = _wrapped(numeric)
    return np.ascontiguousarray(frame, dtype=np.uint8), 0, len(frame)


def _nanoleaf_layout(version: int, panel_ids: tuple[int, ...]) -> None:
    """NanoleafSender's layout rule; the caller has checked version is 1 or 2."""
    if not isinstance(panel_ids, tuple):
        raise TypeError("panel_ids must be an immutable tuple")
    maximum = 255 if version == 1 else 8188
    if not 1 <= len(panel_ids) <= maximum or len(set(panel_ids)) != len(panel_ids):
        raise ValueError("panel IDs must be unique and fit one datagram")
    for panel_id in panel_ids:
        _integer(panel_id, "panel ID", 0, 255 if version == 1 else 65535)


def _nanoleaf_frame(frame: Frame, panels: int) -> tuple[Frame, int, int]:
    """One clamped RGB level per configured panel, as NanoleafSender sends."""
    normalized, kind, count = _rgb(frame, panels, "clip")
    if count != panels:
        raise ValueError("RGB shape must match every configured panel")
    return normalized, kind, count


def encode_adalight(frame: Frame, color_order: str) -> bytes:
    """Adafruit inclusive u16 count (N-1), checksum and ordered RGB."""
    _color(color_order, "None")
    data, kind, count = _rgb(frame, 65536, "wrap")
    return _native.encode_adalight(data, kind, count, color_order)


@dataclass(frozen=True)
class AwaCalibration:
    """How an RGBW receiver makes white, each from 0 to 255.

    gain is the strength of the white LEDs. red, green and blue are what one of
    them at full strength replaces of each color.
    """

    gain: int
    red: int
    green: int
    blue: int

    def __post_init__(self) -> None:
        _integer(self.gain, "gain", 0, 255)
        _integer(self.red, "red", 0, 255)
        _integer(self.green, "green", 0, 255)
        _integer(self.blue, "blue", 0, 255)


def encode_awa(
    frame: Frame,
    color_order: str,
    *,
    white_mode: str = "None",
    calibration: AwaCalibration | None = None,
) -> bytes:
    """A frame for a HyperSerial board: Adalight's with three check bytes.

    It takes 1 to 4096 LEDs: the board drops a longer frame without a word, so more
    raise ValueError here. With a white_mode other than "None" each LED has a fourth
    level, which only the firmware for SK6812 shows as white. Without it that firmware
    makes white by itself, as the calibration says from the next frame on.
    docs/protocols/awa.md has the details.
    """
    _color(color_order, white_mode)
    if calibration is not None and white_mode != "None":
        raise ValueError("a calibration is for the white that the receiver makes")
    levels = (
        None
        if calibration is None
        else (calibration.gain, calibration.red, calibration.green, calibration.blue)
    )
    data, kind, count = _rgb(frame, 4096, "wrap")
    return _native.encode_awa(data, kind, count, color_order, white_mode, levels)


def encode_openrgb(frame: Frame, device_id: int) -> bytes:
    """OpenRGB protocol-v3 UPDATELEDS packet for a little-endian session."""
    _integer(device_id, "device_id", 0, 2**32 - 1)
    data, kind, count = _rgb(frame, 65535, "wrap")
    return _native.encode_openrgb(data, kind, count, device_id)


def encode_hue(
    frame: Frame, entertainment_id: str, channel_ids: tuple[int, ...], sequence: int
) -> bytes:
    """HueStream v2 bytes for the caller's DTLS session."""
    identifier = _hue_layout(entertainment_id, channel_ids, sequence)
    data, kind, count = _rgb(frame, 256, "strict")
    if len(channel_ids) != count:
        raise ValueError("channel IDs must match RGB pixels")
    return _native.encode_hue(data, kind, count, identifier, channel_ids, sequence)


def encode_govee(frame: Frame, stretch: bool) -> bytes:
    """Complete current LedFx Razer JSON envelope for the existing socket."""
    if type(stretch) is not bool:
        raise TypeError("stretch must be bool")
    data, kind, count = _rgb(frame, 255, "wrap")
    return _native.encode_govee(data, kind, count, stretch)


def encode_nanoleaf_anim_data(
    frame: Frame, version: int, panel_ids: tuple[int, ...]
) -> str:
    """Nanoleaf custom-display animData, as LedFx's TCP mode sends it.

    The text is ``"<panels> <id> 1 <r> <g> <b> 0 0 ..."`` in panel_ids order:
    one frame per panel, white 0, transition 0, for the caller's HTTP PUT. Layout and frame checks are NanoleafSender's. Levels
    clamp to 0..255 then truncate, so a huge level becomes 255 rather than 0;
    NaN and infinite levels raise ValueError.
    """
    _integer(version, "version", 1, 2)
    _nanoleaf_layout(version, panel_ids)
    data, kind, count = _nanoleaf_frame(frame, len(panel_ids))
    return _native.encode_nanoleaf_anim_data(data, kind, count, version, panel_ids)


def encode_yeelight(
    frame: Frame,
    method: YeelightMethod,
    message_id: int = 1,
    *,
    off_for_black: bool = False,
) -> bytes:
    """The command lines that show one pixel, for a Yeelight lamp in music mode.

    The levels and ``method`` are YeelightSender's. The lines do not depend on what the
    lamp showed before. All have the same ``message_id``. The caller leaves out colors
    that have not changed.

    Black is the dimmest light, at 1 percent. With ``off_for_black`` it switches the
    light off, and by what others report a lamp then ends its music mode.
    """
    _integer(message_id, "message_id", 1, 2**31 - 1)
    if type(off_for_black) is not bool:
        raise TypeError("off_for_black must be bool")
    data, kind, _ = _rgb(frame, 1, "clip")
    return _native.encode_yeelight(
        data, kind, _yeelight_method(method), message_id, off_for_black
    )


class RGBGather:
    """Cached RGB permutation; SDK authentication and chunking remain external."""

    def __init__(self, permutation: tuple[int, ...]) -> None:
        if not isinstance(permutation, tuple):
            raise TypeError("permutation must be an immutable tuple")
        count = len(permutation)
        if not 1 <= count <= 1_000_000:
            raise ValueError("invalid RGB count")
        for index in permutation:
            _integer(index, "pixel index", 0, count - 1)
        if len(set(permutation)) != count:
            raise ValueError("indices must form a complete permutation")
        self._count = count
        self._engine = _native.RGBGather(permutation)

    def encode(self, frame: Frame) -> bytes:
        normalized, kind, count = _rgb(frame, self._count, "wrap")
        if count != self._count:
            raise ValueError("RGB shape must match permutation")
        return self._engine.encode(normalized, kind)
