"""LIFX's datagrams, its colours, the pacing by acknowledgements and UDP ownership."""

import colorsys
import itertools
import socket
import struct
import time
from collections.abc import Iterator
from pathlib import Path

import numpy as np
import pytest
from busy_engine import assert_waits_without_the_gil
from numpy.typing import NDArray

from led_protocols import LifxSender

RECORDED = Path(__file__).parent / "reference" / "lifx"
SERIAL = bytes.fromhex("d073d5010203")
SOURCE = 0x12345678
ACKNOWLEDGEMENT = 45


def lamp(
    leds: int,
    tile_size: tuple[int, int] | None = None,
    source_pixels: tuple[int | None, ...] | None = None,
    pixel_count: int | None = None,
) -> LifxSender:
    """A sender whose every LED shows the pixel of its own number, unless told."""
    return LifxSender._test_sender(
        serial=SERIAL,
        source=SOURCE,
        tile_size=tile_size,
        pixel_count=pixel_count or leds,
        source_pixels=source_pixels or tuple(range(leds)),
    )


def packets(sender: LifxSender) -> list[bytes]:
    return [packet for packet, _ in sender._engine.captures()]


def numbered(pixels: int) -> NDArray[np.uint8]:
    return (np.arange(pixels * 3) * 89 % 256).astype(np.uint8).reshape(-1, 3)


def colors(packet: bytes, start: int, count: int) -> list[tuple[int, ...]]:
    """The colours in a packet: hue, saturation, brightness, kelvin."""
    return list(struct.iter_unpack("<4H", packet[start : start + count * 8]))


@pytest.mark.parametrize(
    ("name", "leds", "tile_size"),
    [
        ("strip-100", 100, None),
        ("strip-300", 300, None),
        ("tiles-2x8x8", 128, (8, 8)),
        ("ceiling-16x8", 128, (16, 8)),
        ("ceilings-2x16x8", 256, (16, 8)),
        ("candle-5x6", 30, (5, 6)),
    ],
)
def test_a_frame_is_what_lifx_async_sends(
    name: str, leds: int, tile_size: tuple[int, int] | None
) -> None:
    sender = lamp(leds, tile_size)
    assert sender.send(numbered(leds))
    recorded = (RECORDED / f"{name}.bin").read_bytes()
    for packet in packets(sender):
        other, recorded = recorded[: len(packet)], recorded[len(packet) :]
        start = {510: 44, 715: 46}.get(int.from_bytes(packet[32:34], "little"))
        assert packet[:start] == other[:start]
        if start is not None:
            count = (len(packet) - start) // 8
            ours, theirs = (colors(data, start, count) for data in (packet, other))
            # The recorded colors were made with another formula, which rounds down.
            assert np.abs(np.subtract(ours, theirs)).max() <= 1
    assert not recorded


def test_colors_follow_the_makers_description() -> None:
    """https://lan.developer.lifx.com/docs/representing-color-with-hsbk, for the hue,
    saturation and brightness that Python's colorsys has."""
    levels = range(0, 256, 5)
    rgb = list(itertools.product(levels, repeat=3))
    hsb = np.array([colorsys.rgb_to_hsv(r / 255, g / 255, b / 255) for r, g, b in rgb])
    exact = hsb * (0x10000, 0xFFFF, 0xFFFF)
    got: list[tuple[int, ...]] = []
    for start in range(0, len(rgb), 65535):
        part = np.array(rgb[start : start + 65535], np.uint8)
        sender = lamp(len(part))
        assert sender.send(part)
        sent = b"".join(packet[44:] for packet in packets(sender))
        got += colors(sent, 0, len(part))
    off = np.array(got)[:, :3] - exact
    off[:, 0] = (off[:, 0] + 0x8000) % 0x10000 - 0x8000  # the hue is a circle
    # Each is the nearest whole number. 1e-6 is for what colorsys rounds itself.
    assert np.abs(off).max() <= 0.5 + 1e-6
    assert {color[3] for color in got} == {3500}


def test_leds_take_their_own_pixel_or_stay_dark() -> None:
    sender = lamp(4, None, source_pixels=(2, None, 0, 2), pixel_count=4)
    red, green, blue = [255, 0, 0], [0, 255, 0], [0, 0, 255]
    sender.send(np.array([red, green, blue, red], np.uint8))
    assert colors(packets(sender)[0], 44, 4) == [
        (43691, 65535, 65535, 3500),
        (0, 0, 0, 3500),
        (0, 65535, 65535, 3500),
        (43691, 65535, 65535, 3500),
    ]


@pytest.mark.parametrize("dtype", [np.int64, np.float16, np.float32, np.float64])
def test_levels_clamp_then_truncate(dtype: type[np.number]) -> None:
    sender = lamp(1)
    assert sender.send(np.array([[-7, 300, 12.9]]).astype(dtype))
    expected = lamp(1)
    assert expected.send(bytes([0, 255, 12]))
    assert packets(sender) == packets(expected)


def test_an_invalid_frame_sends_nothing() -> None:
    sender = lamp(2)
    for frame in (
        np.array([[1, 2, 3], [4, 5, np.nan]]),
        np.zeros((1, 3)),
        np.zeros((3, 3)),
        np.zeros((2, 4)),
        bytes(5),
    ):
        with pytest.raises(ValueError):
            sender.send(frame)
    assert packets(sender) == []


@pytest.mark.parametrize(
    ("changes", "error"),
    [
        ({"serial": bytes(5)}, ValueError),
        ({"serial": bytes(8)}, ValueError),
        ({"serial": "d073d5010203"}, TypeError),
        ({"source": 1}, ValueError),
        ({"source": 2**32}, ValueError),
        ({"port": 0}, ValueError),
        ({"pixel_count": 0}, ValueError),
        ({"source_pixels": ()}, ValueError),
        ({"source_pixels": (0, 2)}, ValueError),
        ({"source_pixels": [0, 1]}, TypeError),
        ({"source_pixels": (0,) * 65536}, ValueError),
        ({"tile_size": (2, 2)}, ValueError),
        ({"tile_size": (0, 1)}, ValueError),
        ({"tile_size": (65, 1)}, ValueError),
        ({"tile_size": (2,)}, ValueError),
        ({"tile_size": [2, 1]}, TypeError),
        ({"tile_size": (1, 1), "source_pixels": (0,) * 256}, ValueError),
    ],
)
def test_a_light_that_cannot_be_is_refused(
    changes: dict[str, object], error: type[Exception]
) -> None:
    settings: dict[str, object] = {
        "serial": SERIAL,
        "source": SOURCE,
        "tile_size": None,
        "pixel_count": 2,
        "source_pixels": (0, 1),
    }
    with pytest.raises(error):
        LifxSender._test_sender(**(settings | changes))  # type: ignore[arg-type]


@pytest.fixture
def light() -> Iterator[socket.socket]:
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as receiver:
        receiver.bind(("127.0.0.1", 0))
        receiver.settimeout(2)
        yield receiver


def sent_in_time(sender: LifxSender, frame: NDArray[np.uint8]) -> bool:
    """Send the frame again until it goes out, as an answer takes a moment to
    arrive, but not for the second after which an unanswered frame is forgotten."""
    give_up_at = time.monotonic() + 0.5
    while not sender.send(frame):
        if time.monotonic() > give_up_at:
            return False
        time.sleep(0.001)
    return True


def test_a_light_that_answers_gets_every_frame(light: socket.socket) -> None:
    """A large tile: the light acknowledges the copy, the last packet."""
    sender = LifxSender(
        destination="127.0.0.1",
        port=light.getsockname()[1],
        serial=SERIAL,
        source=SOURCE,
        tile_size=(16, 8),
        pixel_count=128,
        source_pixels=tuple(range(128)),
    )
    frame = numbered(128)
    try:
        for number in range(100):  # the sequence numbers start again on the way
            assert sent_in_time(sender, frame)
            received = [light.recvfrom(2048) for _ in range(3)]
            first = number * 3
            assert [packet[23] for packet, _ in received] == [
                (first + i) % 256 for i in range(3)
            ]
            assert [packet[22] for packet, _ in received] == [0, 0, 2]
            commit, address = received[-1]
            answer = bytearray(commit[:36])
            answer[0:2] = (36).to_bytes(2, "little")
            answer[32:34] = ACKNOWLEDGEMENT.to_bytes(2, "little")
            light.sendto(answer, address)
        # Now it does not answer: two more go out at most.
        assert sent_in_time(sender, frame)
        assert not all(sender.send(frame) for _ in range(2))
    finally:
        sender.close()
    sender.close()
    assert sender.closed
    with pytest.raises(RuntimeError):
        sender.send(frame)


@pytest.mark.parametrize("operation", ["send", "close"])
def test_contended_calls_release_the_gil(operation: str) -> None:
    sender = lamp(1)
    try:
        assert_waits_without_the_gil(
            sender._engine._test_hold_lock,
            lambda: sender.send(bytes(3)) if operation == "send" else sender.close(),
        )
    finally:
        sender.close()
