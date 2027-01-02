"""The short way of a common frame gives what the way through Python gives."""

import sys
from collections.abc import Callable
from typing import cast
from uuid import UUID

import numpy as np
import pytest
from busy_engine import assert_waits_without_the_gil
from numpy.typing import DTypeLike

from led_protocols import (
    ArtNetSender,
    DDPSender,
    DmxUsbProEncoder,
    LifxSender,
    NanoleafSender,
    OPCSender,
    OSCSender,
    TwinklySender,
    UDPRealtimeSender,
    WizSender,
    YeelightSender,
    _native,
    encoders,
)
from led_protocols.dmx_usb_pro import DmxUsbProLayout
from led_protocols.e131 import ChannelLayout, E131Destinations, E131Sender
from led_protocols.frames import Frame

LEDS = 6
CHANNELS = LEDS * 3


class DmxUsbProLight:
    """A light of a box, whose pictures are its packets."""

    def __init__(self) -> None:
        self._engine = self
        self._encoder = DmxUsbProEncoder()
        self.part = self._encoder.add(DmxUsbProLayout(pixel_count=LEDS))

    def send(self, frame: Frame) -> None:
        self.part.fill(frame)

    def captures(self) -> list[bytes]:
        return [self._encoder.encode()]

    def close(self) -> None:
        self.part.remove()


Sender = (
    DmxUsbProLight
    | E131Sender
    | ArtNetSender
    | DDPSender
    | OPCSender
    | OSCSender
    | UDPRealtimeSender
    | NanoleafSender
    | TwinklySender
    | LifxSender
    | WizSender
    | YeelightSender
)
# These answer with a bool of their own.
WITH_AN_ANSWER = (
    LifxSender,
    OSCSender,
    UDPRealtimeSender,
    WizSender,
    YeelightSender,
)


class ThroughPython:
    """An engine, or a part of one, for which no frame is common."""

    def __init__(self, native: object, answer: bool | None) -> None:
        self._native = native
        self._answer = answer

    def send_common(self, *_: object) -> bool | None:
        return self._answer

    fill_common = send_common

    def __getattr__(self, name: str) -> object:
        return getattr(self._native, name)


def artnet(white_mode: str = "None") -> ArtNetSender:
    return ArtNetSender._test_sender(
        destination="127.0.0.1",
        port=6454,
        universe=0,
        packet_size=510,
        even_packet_size=True,
        dmx_start_address=1,
        pixel_count=LEDS,
        pixels_per_device=0,
        pre_amble=b"",
        post_amble=b"",
        rgb_order="RGB",
        white_mode=white_mode,
        broadcast=False,
        mode="capture",
    )


def realtime(mode: str, minimise: bool) -> UDPRealtimeSender:
    return UDPRealtimeSender._test_sender(
        destination="127.0.0.1",
        pixel_count=LEDS,
        packet_type=mode,
        timeout=2,
        minimise_traffic=minimise,
        mode="capture",
    )


def twinkly(source_pixels: tuple[int, ...], order: tuple[int, ...]) -> TwinklySender:
    return TwinklySender._test_sender(
        version=3,
        token=bytes(8),
        pixel_count=LEDS,
        source_pixels=source_pixels,
        channel_order=order,
    )


MAKERS: dict[str, Callable[[], Sender]] = {
    "e131": lambda: E131Sender._test_sender(
        ChannelLayout(CHANNELS),
        E131Destinations.unicast("127.0.0.1"),
        source_name="test",
        cid=UUID(int=1),
        mode="capture",
    ),
    "artnet": artnet,
    "artnet_white": lambda: artnet("Accurate"),
    "ddp": lambda: DDPSender._test_sender(
        CHANNELS, destination="127.0.0.1", mode="capture"
    ),
    "opc": lambda: OPCSender._test_sender(
        LEDS, destination="127.0.0.1", mode="capture"
    ),
    "osc": lambda: OSCSender._test_sender(
        destination="127.0.0.1",
        pixel_count=LEDS,
        path="/leds",
        send_type="All_To_One",
        mode="capture",
    ),
    "realtime": lambda: realtime("DRGB", minimise=False),
    "realtime_minimised": lambda: realtime("DRGB", minimise=True),
    "realtime_changes": lambda: realtime("WARLS", minimise=False),
    "nanoleaf": lambda: NanoleafSender._test_sender(
        destination="127.0.0.1",
        port=60222,
        version=2,
        panel_ids=tuple(range(LEDS)),
        mode="capture",
    ),
    "twinkly": lambda: twinkly(tuple(range(LEDS)), (0, 1, 2)),
    "twinkly_moved": lambda: twinkly((5, 4, 3, 2, 1, 0), (1, 0, 2)),
    "lifx": lambda: LifxSender._test_sender(
        serial=bytes(6),
        source=2,
        tile_size=None,
        pixel_count=LEDS,
        source_pixels=tuple(range(LEDS)),
    ),
    "wiz": lambda: WizSender._test_sender(run_widths=(1,) * LEDS),
    "dmx_usb_pro": DmxUsbProLight,
}
REFUSALS = (TypeError, ValueError, OverflowError, RuntimeError, BufferError)
# These count the levels of an array, whatever its shape.
ANY_SHAPE = ("e131", "ddp")


class Subclass(np.ndarray):
    pass


def levels(dtype: DTypeLike = np.uint8) -> np.ndarray:
    return (np.arange(CHANNELS).reshape(LEDS, 3) * 13 % 256).astype(dtype)


def read_only() -> np.ndarray:
    frame = levels()
    frame.setflags(write=False)
    return frame


def unaligned() -> np.ndarray:
    raw = np.frombuffer(b"\0" + levels(np.float32).tobytes(), np.uint8)
    return raw[1:].view(np.float32).reshape(LEDS, 3)


def with_level(value: float, dtype: DTypeLike) -> np.ndarray:
    frame = levels(dtype)
    frame[3, 1] = value
    return frame


def released() -> memoryview:
    view = memoryview(bytes(CHANNELS))
    view.release()
    return view


COMMON: dict[str, Callable[[], object]] = {
    "uint8": levels,
    "float32": lambda: levels(np.float32),
    "float64": lambda: levels(np.float64),
    "read_only": read_only,
    "bytes": lambda: levels().tobytes(),
    "bytearray": lambda: bytearray(levels().tobytes()),
    "memoryview": lambda: memoryview(levels().tobytes()),
    "memoryview_of_rows": lambda: memoryview(levels()),
    "fraction": lambda: with_level(7.9, np.float32),
    "negative": lambda: with_level(-3.5, np.float64),
    "nan": lambda: with_level(float("nan"), np.float32),
    "infinity": lambda: with_level(float("inf"), np.float64),
    "huge": lambda: with_level(1e30, np.float32),
}
UNCOMMON: dict[str, Callable[[], object]] = {
    "fortran": lambda: np.asfortranarray(levels()),
    "every_second": lambda: np.repeat(levels(), 2, axis=0)[::2],
    "reversed": lambda: levels(np.float32)[::-1],
    "unaligned": unaligned,
    "subclass": lambda: levels().view(Subclass),
    "big_endian": lambda: levels(">f4"),
    "int8": lambda: (levels() % 100).astype(np.int8),
    "int64": lambda: levels(np.int64),
    "uint16": lambda: levels(np.uint16),
    "bool": lambda: levels(np.bool_),
    "float16": lambda: levels(np.float16),
    "longdouble": lambda: levels(np.longdouble),
    "complex": lambda: levels(np.complex64),
    "object": lambda: levels(object),
    "fields": lambda: np.zeros((LEDS, 3), [("level", np.uint8)]),
    "no_dimension": lambda: np.array(1, np.uint8),
    "empty": lambda: np.zeros((0, 3), np.uint8),
    "one_more": lambda: np.zeros((LEDS + 1, 3), np.uint8),
    "one_level_more": lambda: bytes(CHANNELS + 1),
    "short_bytes": lambda: bytes(3),
    "no_bytes": lambda: b"",
    "other_format": lambda: memoryview(bytes(CHANNELS)).cast("@B"),
    "chars": lambda: memoryview(bytes(CHANNELS)).cast("c"),
    "floats_in_a_memoryview": lambda: memoryview(levels(np.float32)),
    "memoryview_with_gaps": lambda: memoryview(bytes(2 * CHANNELS))[::2],
    "released": released,
    "list": lambda: levels().tolist(),
    "none": lambda: None,
}
SHAPED: dict[str, Callable[[], object]] = {
    "flat": lambda: levels().reshape(-1),
    "two_columns": lambda: levels(np.float32).reshape(-1, 2),
    "three_dimensions": lambda: levels().reshape(1, LEDS, 3),
}


def native(sender: Sender) -> tuple[object, str]:
    """Who has what send() calls, and under which name."""
    if isinstance(sender, DmxUsbProLight):
        return sender.part, "_native"
    return sender, "_part" if hasattr(sender, "_part") else "_engine"


def through_python(sender: Sender) -> Sender:
    """The same sender, for which no frame is common."""
    owner, name = native(sender)
    answer = None if isinstance(sender, WITH_AN_ANSWER) else False
    setattr(owner, name, ThroughPython(getattr(owner, name), answer))
    return sender


def outcome(sender: Sender, frame: Callable[[], object]) -> tuple[object, ...]:
    """Two frames, so that a comparison with the last one is in it too."""
    results: list[object] = []
    for _ in range(2):
        try:
            results.append(sender.send(cast(Frame, frame())))
        except REFUSALS as error:
            results.append((type(error), str(error)))
    return *results, sender._engine.captures()


@pytest.mark.parametrize("make", MAKERS.values(), ids=MAKERS)
@pytest.mark.parametrize(
    "frame",
    [*COMMON.values(), *UNCOMMON.values(), *SHAPED.values()],
    ids=[*COMMON, *UNCOMMON, *SHAPED],
)
def test_both_ways_give_the_same(
    make: Callable[[], Sender], frame: Callable[[], object]
) -> None:
    assert outcome(make(), frame) == outcome(through_python(make()), frame)


def yeelight() -> YeelightSender:
    sender = YeelightSender._test_sender(method="set_scene", clock=lambda: 0.0)
    sender.open_session()
    token = b"0123456789abcdef" * 2
    sender._engine._test_answer(
        b'{"method":"udp_sess_token","params":{"token":"%b"}}' % token
    )
    return sender


def test_a_pixel_is_the_same_both_ways() -> None:
    frames: list[object] = [
        *(levels(dtype)[:1] for dtype in (np.uint8, "f4", "f8", ">f4", "i8", "f2")),
        levels().tobytes()[:3],
        with_level(float("nan"), np.float32)[3:4],
        with_level(-3.5, np.float64)[3:4],
        levels()[:2],
        levels()[0],
        bytes(4),
        None,
    ]
    for frame in frames:
        outcomes = [
            outcome(sender, lambda frame=frame: frame)
            for sender in (yeelight(), through_python(yeelight()))
        ]
        assert outcomes[0] == outcomes[1], frame
    assert yeelight()._engine.send_common(levels()[:1], 0.0) is True
    assert yeelight()._engine.send_common(levels("i8")[:1], 0.0) is None


def is_common(sender: Sender, frame: object) -> bool:
    engine = getattr(*native(sender))
    if isinstance(sender, DmxUsbProLight):
        return engine.fill_common(frame)
    clock = isinstance(sender, (E131Sender, OSCSender, UDPRealtimeSender))
    return engine.send_common(frame, *[0.0] * clock) not in (None, False)


@pytest.mark.parametrize("name", MAKERS)
def test_which_frames_are_common(name: str) -> None:
    for frame in ("uint8", "float32", "float64", "read_only", "bytes", "bytearray"):
        assert is_common(MAKERS[name](), COMMON[frame]()), frame
    nothing = MAKERS[name]()._engine.captures()
    for label, uncommon in UNCOMMON.items():
        sender = MAKERS[name]()
        assert not is_common(sender, uncommon()), label
        assert sender._engine.captures() == nothing, label
    for label, shaped in SHAPED.items():
        assert is_common(MAKERS[name](), shaped()) == (name in ANY_SHAPE), label


@pytest.mark.parametrize("name", MAKERS)
def test_a_closed_sender_refuses_a_common_frame(name: str) -> None:
    sender = MAKERS[name]()
    sender.close()
    with pytest.raises(RuntimeError, match="sender closed|part removed"):
        sender.send(levels())


@pytest.mark.skipif(
    not getattr(sys, "_is_gil_enabled", lambda: True)(),
    reason="without a GIL a thread can always come in between",
)
# The others copy a frame under the lock of their part, which nobody holds here.
@pytest.mark.parametrize(
    "name", ["ddp", "opc", "osc", "realtime", "nanoleaf", "twinkly", "lifx", "wiz"]
)
@pytest.mark.parametrize("common", [True, False])
@pytest.mark.parametrize("fits", [True, False])
def test_a_frame_may_move_while_its_send_waits(
    name: str, common: bool, fits: bool
) -> None:
    frame = levels(np.float64)
    taken: list[np.ndarray] = []

    def move() -> None:
        """Give the levels another place. Something else then has the old one."""
        frame.resize((LEDS * 1000, 3), refcheck=False)
        taken.extend(levels(np.float64) for _ in range(100))
        if fits:
            frame.resize((LEDS, 3), refcheck=False)
        frame[:] = 200

    def send() -> None:
        if fits:
            sender.send(frame)
        else:
            with pytest.raises(ValueError, match="frame"):
                sender.send(frame)

    sender, other = MAKERS[name](), MAKERS[name]()
    assert not isinstance(sender, DmxUsbProLight)
    if not common:
        through_python(sender)
    assert_waits_without_the_gil(sender._engine._test_hold_lock, send, move)
    if fits:
        other.send(np.full((LEDS, 3), 200, np.float64))
    assert sender._engine.captures() == other._engine.captures()


@pytest.mark.parametrize("channels", [3, 4])
def test_the_encoders_know_the_same_frames(
    monkeypatch: pytest.MonkeyPatch, channels: int
) -> None:
    def result(frame: Callable[[], object], limit: int) -> object:
        try:
            data, kind, count = encoders._pixels(cast(Frame, frame()), channels, limit)
            return bytes(memoryview(data).cast("B")), kind, count
        except REFUSALS as error:
            return type(error), str(error)

    frames = {**COMMON, **UNCOMMON, **SHAPED}
    frames["rgbw"] = lambda: levels().reshape(-1, 2).repeat(2, axis=1)
    short = {
        (name, limit): result(frame, limit)
        for name, frame in frames.items()
        for limit in (LEDS, LEDS - 1)
    }

    def never(*_: object) -> None: ...

    monkeypatch.setattr(_native, "common_pixels", never)
    for (name, limit), expected in short.items():
        assert result(frames[name], limit) == expected, (name, limit)
