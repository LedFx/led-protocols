"""What senders and encoders check and convert alike."""

import re
from typing import Literal, cast, get_args

import numpy as np
from numpy.typing import NDArray

RGB_ORDERS = ("RGB", "RBG", "GRB", "GBR", "BRG", "BGR")
WHITE_MODES = ("None", "Zero", "Brighter", "Accurate")


def _color(rgb_order: str, white_mode: str) -> None:
    if rgb_order not in RGB_ORDERS:
        raise ValueError("invalid RGB order")
    if white_mode not in WHITE_MODES:
        raise ValueError("invalid white mode")


def _choice(value: str, name: str, choices: object) -> None:
    """Refuse a value that is not in a Literal."""
    if value not in get_args(choices):
        allowed = ", ".join(map(repr, get_args(choices)))
        raise ValueError(f"{name} must be one of {allowed}, not {value!r}")


def _placement(pixels_per_device: int, pre_amble: bytes, post_amble: bytes) -> None:
    if type(pixels_per_device) is not int or pixels_per_device < 0:
        raise ValueError("pixels_per_device must be a nonnegative integer")
    if not isinstance(pre_amble, bytes) or not isinstance(post_amble, bytes):
        raise TypeError("ambles must be bytes")


def _placed_channels(
    pixel_count: int,
    pixels_per_device: int,
    pre_amble: bytes,
    post_amble: bytes,
    white_mode: str,
) -> int:
    """All channels of a light. An incomplete last group of LEDs is left out."""
    group = pixels_per_device if 0 < pixels_per_device <= pixel_count else pixel_count
    leds = group * (3 if white_mode == "None" else 4)
    return (pixel_count // group) * (len(pre_amble) + leds + len(post_amble))


def _integer(value: int, name: str, low: int, high: int) -> None:
    if type(value) is not int:
        raise TypeError(f"{name} must be an integer")
    if not low <= value <= high:
        raise ValueError(f"{name} must be between {low} and {high}")


_UUID = re.compile("[0-9A-Fa-f]{8}(-[0-9A-Fa-f]{4}){3}-[0-9A-Fa-f]{12}")


def _seconds(value: float, name: str) -> float:
    """A time to wait, which can be 0."""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise TypeError(f"{name} must be a number of seconds")
    if not 0 <= value < float("inf"):
        raise ValueError(f"{name} must be 0 or more, and finite")
    return value


def _hue_layout(
    entertainment_id: str, channel_ids: tuple[int, ...], sequence: int
) -> bytes:
    """The entertainment area's ID as HueStream carries it, if all three are valid."""
    if not isinstance(entertainment_id, str) or not _UUID.fullmatch(entertainment_id):
        raise ValueError("entertainment_id must be an ASCII UUID")
    _integer(sequence, "sequence", 0, 255)
    if not isinstance(channel_ids, tuple):
        raise TypeError("channel_ids must be an immutable tuple")
    if not 1 <= len(channel_ids) <= 256:
        raise ValueError("invalid Hue channel count")
    for channel in channel_ids:
        _integer(channel, "channel ID", 0, 255)
    if len(set(channel_ids)) != len(channel_ids):
        raise ValueError("channel IDs must be unique")
    return entertainment_id.encode("ascii")


YeelightMethod = Literal["set_scene", "bg_set_scene", "bg_set_rgb"]


def _yeelight_method(method: str) -> str:
    methods = get_args(YeelightMethod)
    if method not in methods:
        raise ValueError(f"method must be one of {', '.join(methods)}")
    return method


def _converted(frame: NDArray[np.generic], dtype: str) -> NDArray[np.generic]:
    """A copy in C order, whose type has the letter by which the engines know it.

    np.ascontiguousarray can keep the letter of a type that is equal: for a long double
    that is "g", also where it has the 8 bytes of float64, as on Windows and 32 bit ARM.
    """
    return frame.astype(dtype, order="C")


def _clamped(levels: NDArray[np.generic]) -> NDArray[np.uint8]:
    """Levels of any type as bytes: cut off, and clamped to 0 to 255."""
    numeric = cast(NDArray[np.number | np.bool_], levels)
    if np.isnan(numeric).any():
        raise ValueError("a level is NaN")
    return cast(NDArray[np.uint8], _converted(np.clip(numeric, 0, 255), "B"))


def _levels(frame: NDArray[np.generic]) -> tuple[NDArray[np.generic], int]:
    """An array as the engines take it, and its kind.

    That is 0 for bytes, 1 for float32 and 2 for float64, which the engines clamp.
    """
    dtype = frame.dtype
    if dtype.kind not in "buif":
        raise ValueError("unsupported channel dtype")
    # By its letter: a long double can equal float64 and still export another format.
    if dtype.isnative and dtype.char in "Bfd":
        return np.require(frame, requirements=["C", "A"]), "Bfd".index(dtype.char)
    if dtype.kind == "f":
        with np.errstate(over="ignore"):
            wide = _converted(frame, "d")
        if dtype.char != "g" or np.array_equal(wide, frame):
            return wide, 2
    return _clamped(frame), 0
