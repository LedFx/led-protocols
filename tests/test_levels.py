"""Every sender and encoder makes the same of a level: one rule for all."""

import struct
from collections.abc import Callable
from uuid import UUID

import numpy as np
import pytest
from colors import sent
from numpy.typing import NDArray

from led_protocols import (
    ArtNetSender,
    DDPSender,
    LifxSender,
    NanoleafSender,
    OPCSender,
    OSCSender,
    TwinklySender,
    UDPRealtimeSender,
    WizSender,
)
from led_protocols._validation import _converted, _levels
from led_protocols.dmx_usb_pro import DmxUsbProEncoder, DmxUsbProLayout
from led_protocols.e131 import ChannelLayout, E131Destinations, E131Sender
from led_protocols.encoders import (
    RGBGather,
    encode_adalight,
    encode_awa,
    encode_govee,
    encode_hue,
    encode_nanoleaf_anim_data,
    encode_openrgb,
    encode_yeelight,
)

AREA = "12345678-1234-1234-1234-123456789abc"
DTYPES = (
    *("uint8", "int8", "int16", "int64", "uint64"),
    *("float16", "float32", "float64", "longdouble", ">i2", ">f4", ">f8"),
)
INFINITY = float("inf")
# What goes out for a level.
RULE = {
    -1.0: 0,
    -0.9: 0,
    0.0: 0,
    7.0: 7,
    254.9: 254,
    255.9: 255,
    256.0: 255,
    300.0: 255,
    -1e300: 0,
    1e300: 255,
    INFINITY: 255,
    -INFINITY: 0,
}


def holds(dtype: np.dtype[np.generic], level: float) -> bool:
    if dtype.kind == "f":
        if np.isinf(level):
            return True
        with np.errstate(over="ignore"):
            return bool(np.isfinite(np.array(level).astype(dtype)))
    limits = np.iinfo(dtype.str)
    return level.is_integer() and limits.min <= level <= limits.max


def levels(dtype: str) -> tuple[NDArray[np.generic], NDArray[np.uint8]]:
    """Two LEDs for each level that the type holds, and the bytes that go out."""
    held = [level for level in RULE if holds(np.dtype(dtype), level)]
    frame = np.repeat(np.array(held).astype(dtype), 6)
    becomes = np.repeat(np.array([RULE[level] for level in held], np.uint8), 6)
    return frame.reshape(-1, 2, 3), becomes.reshape(-1, 2, 3)


Packets = Callable[[NDArray[np.generic]], list[bytes]]


def artnet(white_mode: str) -> ArtNetSender:
    return ArtNetSender._test_sender(
        destination="127.0.0.1",
        port=6454,
        universe=0,
        packet_size=510,
        even_packet_size=True,
        dmx_start_address=1,
        pixel_count=2,
        pixels_per_device=0,
        pre_amble=b"",
        post_amble=b"",
        rgb_order="GRB",
        white_mode=white_mode,
        broadcast=False,
        mode="capture",
    )


def realtime(packet_type: str) -> UDPRealtimeSender:
    return UDPRealtimeSender._test_sender(
        destination="127.0.0.1",
        pixel_count=2,
        packet_type=packet_type,
        timeout=2,
        minimise_traffic=True,
        mode="capture",
    )


SENDERS = {
    "e131": lambda: E131Sender._test_sender(
        ChannelLayout(6),
        E131Destinations.unicast("127.0.0.1"),
        source_name="test",
        cid=UUID(int=1),
        mode="capture",
    ),
    "artnet": lambda: artnet("None"),
    "artnet_white": lambda: artnet("Accurate"),
    "ddp": lambda: DDPSender._test_sender(6, destination="127.0.0.1", mode="capture"),
    "opc": lambda: OPCSender._test_sender(2, destination="127.0.0.1", mode="capture"),
    "realtime": lambda: realtime("DRGB"),
    "realtime_changes": lambda: realtime("WARLS"),
    "nanoleaf": lambda: NanoleafSender._test_sender(
        destination="127.0.0.1", port=60222, version=2, panel_ids=(1, 2), mode="capture"
    ),
    "twinkly": lambda: TwinklySender._test_sender(
        version=3,
        token=bytes(8),
        pixel_count=2,
        source_pixels=(1, 0),
        channel_order=(0, 1, 2),
    ),
    "lifx": lambda: LifxSender._test_sender(
        serial=bytes(6),
        source=2,
        tile_size=None,
        pixel_count=2,
        source_pixels=(0, 1),
    ),
    "wiz": lambda: WizSender._test_sender(run_widths=(1, 1)),
}


def osc() -> OSCSender:
    return OSCSender._test_sender(
        destination="127.0.0.1",
        pixel_count=2,
        path="/leds",
        send_type="All_To_One",
        mode="capture",
    )


def packets_of(name: str) -> Packets:
    def packets(frame: NDArray[np.generic]) -> list[bytes]:
        sender = SENDERS[name]()
        sender.send(frame)
        return sent(sender)

    return packets


def dmx_usb_pro(frame: NDArray[np.generic]) -> list[bytes]:
    encoder = DmxUsbProEncoder()
    encoder.add(DmxUsbProLayout(pixel_count=2)).fill(frame)
    return [encoder.encode()]


ENCODERS: dict[str, Packets] = {
    "adalight": lambda frame: [encode_adalight(frame, "GRB")],
    "awa": lambda frame: [encode_awa(frame, "GRB", white_mode="Accurate")],
    "dmx_usb_pro": dmx_usb_pro,
    # It has one LED. The sender takes its frames in the same way.
    "yeelight": lambda frame: [
        encode_yeelight(led, "set_scene") for led in (frame[:1], frame[1:])
    ],
    "openrgb": lambda frame: [encode_openrgb(frame, 0)],
    "hue": lambda frame: [encode_hue(frame, AREA, (0, 1), 0)],
    "govee": lambda frame: [encode_govee(frame, True)],
    "nanoleaf": lambda frame: [encode_nanoleaf_anim_data(frame, 2, (1, 2)).encode()],
    "gather": lambda frame: [RGBGather((1, 0)).encode(frame)],
}
ALL = {
    **{name: packets_of(name) for name in SENDERS},
    **{f"encode_{name}": packets for name, packets in ENCODERS.items()},
}


@pytest.mark.parametrize("dtype", DTYPES)
@pytest.mark.parametrize("name", ALL)
def test_every_sender_takes_levels_alike(name: str, dtype: str) -> None:
    for frame, becomes in zip(*levels(dtype), strict=True):
        assert ALL[name](frame) == ALL[name](becomes), frame


def in_order(frame: NDArray[np.generic], order: str) -> NDArray[np.generic]:
    """The same frame, differently laid out in memory."""
    if order == "strided":
        return np.repeat(frame, 2, axis=0)[::2]
    return np.asfortranarray(frame) if order == "F" else frame


@pytest.mark.parametrize("order", ["C", "F", "strided"])
def test_the_engines_get_a_type_by_its_own_letter(order: str) -> None:
    for dtype in DTYPES:
        frame, kind = _levels(in_order(np.ones((4, 3), dtype), order))
        assert (frame.dtype.char, frame.flags.c_contiguous) == ("Bfd"[kind], True)
    # Two equal types, as long double and float64 are on Windows and 32 bit ARM.
    one, other = ("l", "q") if np.dtype("l") == np.dtype("q") else ("i", "l")
    frame = np.arange(12).reshape(4, 3).astype(one)
    converted = _converted(in_order(frame, order), other)
    assert converted.dtype.char == memoryview(converted).format == other
    assert converted.tobytes() == frame.tobytes()


def test_these_are_the_bytes() -> None:
    frame = np.array([[-1, 300, 254.9], [1e300, INFINITY, -INFINITY]])
    assert ALL["ddp"](frame)[0][10:] == bytes([0, 255, 254, 255, 255, 0])


@pytest.mark.parametrize("dtype", ["float16", "float32", "float64", "longdouble"])
@pytest.mark.parametrize("name", [name for name in ALL if name != "artnet_white"])
def test_a_level_is_cut_off_in_its_own_precision(name: str, dtype: str) -> None:
    below = np.nextafter(np.array([1, 100, 255, 256, 2, 0], dtype), np.array(0, dtype))
    becomes = np.array([[0, 99, 254], [255, 1, 0]], np.uint8)
    assert ALL[name](below.reshape(2, 3)) == ALL[name](becomes)


@pytest.mark.parametrize("dtype", ["float16", "float32", "float64", "longdouble"])
@pytest.mark.parametrize("name", [*SENDERS, "osc"])
def test_nan_is_no_level_and_sends_nothing(name: str, dtype: str) -> None:
    sender = osc() if name == "osc" else SENDERS[name]()
    frame = np.full((2, 3), INFINITY, dtype)
    frame[1, 1] = np.nan
    with pytest.raises(ValueError, match="a level is NaN"):
        sender.send(frame)
    assert sent(sender) == []


@pytest.mark.parametrize("dtype", ["float16", "float32", "float64", "longdouble"])
@pytest.mark.parametrize("name", ENCODERS)
def test_nan_is_no_level_for_an_encoder(name: str, dtype: str) -> None:
    frame = np.full((2, 3), INFINITY, dtype)
    frame[1, 1] = np.nan
    with pytest.raises(ValueError, match="a level is NaN"):
        ENCODERS[name](frame)


@pytest.mark.parametrize("dtype", DTYPES)
def test_osc_sends_levels_from_0_to_1(dtype: str) -> None:
    for frame, becomes in zip(*levels(dtype), strict=True):
        sender = osc()
        sender.send(frame)
        one = struct.pack(">f", becomes[0, 0] / 255)
        assert sent(sender)[0].endswith(one * 6), frame


WHITE_FIRST = {
    # Red, green, blue as given; then green, red, blue and white as sent.
    (300, 200, 100): (100, 200, 0, 100),
    (1000, 400, 300): (100, 255, 0, 255),
    (100, 50, -20): (70, 120, 0, 0),
    (-5, -5, -5): (0, 0, 0, 0),
}


@pytest.mark.parametrize("dtype", ["int16", "int64", *DTYPES[5:]])
def test_art_net_takes_the_white_from_the_levels_as_given(dtype: str) -> None:
    for given, becomes in WHITE_FIRST.items():
        sender = artnet("Accurate")
        sender.send(np.array([given, given]).astype(dtype))
        assert sent(sender)[0][18:26] == bytes(becomes * 2), given


def test_art_net_takes_white_out_of_the_widest_levels() -> None:
    wide: dict[str, list[tuple[float, float, float]]] = {
        "int8": [(-128, 127, 0)],
        "int64": [(-(2**63), 2**63 - 1, 0)],
        "float32": [(-3e38, 3e38, 0), (-INFINITY, INFINITY, 0)],
        "float64": [(-1e308, 1.7e308, 0), (-INFINITY, INFINITY, 0)],
        "longdouble": [(-INFINITY, INFINITY, 0)],
    }
    for dtype, frames in wide.items():
        for frame in frames:
            sender = artnet("Accurate")
            sender.send(np.array([frame, frame], dtype))
            blue = 128 if dtype == "int8" else 255
            assert sent(sender)[0][18:22] == bytes([255, 0, blue, 0]), (dtype, frame)


@pytest.mark.parametrize("dtype", ["float16", "float32", "float64", "longdouble"])
def test_art_net_shows_endless_light_as_white(dtype: str) -> None:
    sender = artnet("Accurate")
    sender.send(np.full((2, 3), INFINITY, dtype))
    assert sent(sender)[0][18:26] == bytes([0, 0, 0, 255] * 2)
