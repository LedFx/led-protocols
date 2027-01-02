"""The bytes of a frame, for programs that send them over a way of their own.

The frame comes first, then what says which LEDs of the light it is for. All settings are
named, and are called and mean the same as those of the senders.

An array has the shape (N, 3), and bytes have red, green and blue for each LED.
Levels are cut off and clamped to 0 to 255. NaN raises ValueError.
Don't change a frame until the call returns.
"""

from dataclasses import dataclass
from typing import get_args

import numpy as np

from led_protocols import _native
from led_protocols._sender import ColorOrder, WhiteMode
from led_protocols._validation import (
    YeelightMethod,
    _choice,
    _hue_layout,
    _integer,
    _levels,
    _yeelight_method,
)
from led_protocols.frames import Frame

_ORDERS = get_args(ColorOrder)
_WHITES = get_args(WhiteMode)


def _color(color_order: str, white_mode: str | None = None) -> None:
    """Refuse what the senders refuse. Finding the words for it takes longer."""
    if color_order not in _ORDERS:
        _choice(color_order, "color_order", ColorOrder)
    if white_mode is not None and white_mode not in _WHITES:
        _choice(white_mode, "white_mode", WhiteMode)


def _rgb(frame: Frame, limit: int) -> tuple[Frame, int, int]:
    return _pixels(frame, 3, limit)


def _pixels(frame: Frame, channels: int, limit: int) -> tuple[Frame, int, int]:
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
    return *_levels(frame), len(frame)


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
    """One LED per configured panel, as NanoleafSender sends."""
    normalized, kind, count = _rgb(frame, panels)
    if count != panels:
        raise ValueError("RGB shape must match every configured panel")
    return normalized, kind, count


def encode_adalight(frame: Frame, *, color_order: ColorOrder = "RGB") -> bytes:
    """An Adalight frame, for 1 to 65536 LEDs.

    color_order is the order of the light's color channels.
    """
    _color(color_order)
    data, kind, count = _rgb(frame, 65536)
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
    *,
    color_order: ColorOrder = "RGB",
    white_mode: WhiteMode | None = None,
    calibration: AwaCalibration | None = None,
) -> bytes:
    """A frame for a HyperSerial board: Adalight's with three check bytes.

    It takes 1 to 4096 LEDs: the board drops a longer frame without a word, so more
    raise ValueError here.

    With a white_mode, as of DDPSender, each LED has a fourth level, which only the
    firmware for SK6812 shows as white. With "given" a frame has it, as the fourth value of
    each LED. Without a white_mode that firmware makes white by itself, as the calibration
    says from the next frame on. docs/protocols/awa.md has the details.
    """
    _color(color_order, white_mode)
    if calibration is not None:
        if not isinstance(calibration, AwaCalibration):
            raise TypeError("calibration must be an AwaCalibration")
        if white_mode is not None:
            raise ValueError("a calibration is for the white that the receiver makes")
    levels = (
        None
        if calibration is None
        else (calibration.gain, calibration.red, calibration.green, calibration.blue)
    )
    data, kind, count = _pixels(frame, 4 if white_mode == "given" else 3, 4096)
    return _native.encode_awa(data, kind, count, color_order, white_mode, levels)


def encode_openrgb(frame: Frame, device_id: int) -> bytes:
    """OpenRGB's UPDATELEDS packet of protocol 3, for 1 to 65535 LEDs.

    device_id is the number that the server has given the device.
    """
    _integer(device_id, "device_id", 0, 2**32 - 1)
    data, kind, count = _rgb(frame, 65535)
    return _native.encode_openrgb(data, kind, count, device_id)


def encode_hue(
    frame: Frame,
    channel_ids: tuple[int, ...],
    *,
    entertainment_id: str,
    sequence: int = 0,
) -> bytes:
    """A HueStream message of version 2, for a DTLS session of your own.

    It takes at most 20 channels. An area can have more: HueSender sends several messages
    for it, each with a part of the channels. The other arguments are HueSender's.
    """
    identifier = _hue_layout(entertainment_id, channel_ids, sequence)
    if len(channel_ids) > 20:
        raise ValueError(
            f"a Hue message has at most 20 channels, not {len(channel_ids)}"
        )
    data, kind, count = _rgb(frame, 20)
    if len(channel_ids) != count:
        raise ValueError("channel IDs must match RGB pixels")
    return _native.encode_hue(data, kind, count, identifier, channel_ids, sequence)


def encode_govee(frame: Frame, *, stretch: bool = True) -> bytes:
    """The "razer" command of Govee's local control, for 1 to 255 segments.

    With stretch the light spreads the colors over its whole length.
    """
    if type(stretch) is not bool:
        raise TypeError("stretch must be bool")
    data, kind, count = _rgb(frame, 255)
    return _native.encode_govee(data, kind, count, stretch)


def encode_nanoleaf_anim_data(
    frame: Frame, panel_ids: tuple[int, ...], *, version: int = 2
) -> str:
    """The animData of a Nanoleaf custom display, for an HTTP PUT of your own.

    The text is ``"<panels> <id> 1 <r> <g> <b> 0 0 ..."`` in panel_ids order:
    one frame per panel, white 0, transition 0. The arguments are NanoleafSender's.
    """
    _integer(version, "version", 1, 2)
    _nanoleaf_layout(version, panel_ids)
    data, kind, count = _nanoleaf_frame(frame, len(panel_ids))
    return _native.encode_nanoleaf_anim_data(data, kind, count, version, panel_ids)


def encode_yeelight(
    frame: Frame,
    *,
    method: YeelightMethod,
    message_id: int = 1,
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
    data, kind, _ = _rgb(frame, 1)
    return _native.encode_yeelight(
        data, kind, _yeelight_method(method), message_id, off_for_black
    )


class RGBGather:
    """Puts frames in the order of a light, for a maker's own library.

    permutation has for each LED of the light the number of its LED in the frame, and
    color_order is the order of the light's color channels.
    """

    def __init__(
        self, permutation: tuple[int, ...], *, color_order: ColorOrder = "RGB"
    ) -> None:
        if not isinstance(permutation, tuple):
            raise TypeError("permutation must be an immutable tuple")
        count = len(permutation)
        if not 1 <= count <= 1_000_000:
            raise ValueError("invalid RGB count")
        for index in permutation:
            _integer(index, "pixel index", 0, count - 1)
        if len(set(permutation)) != count:
            raise ValueError("indices must form a complete permutation")
        _color(color_order)
        self._count = count
        self._engine = _native.RGBGather(permutation, color_order)

    def encode(self, frame: Frame) -> bytes:
        normalized, kind, count = _rgb(frame, self._count)
        if count != self._count:
            raise ValueError("RGB shape must match permutation")
        return self._engine.encode(normalized, kind)
