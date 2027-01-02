"""LIFX's datagrams, its colours, the pacing by acknowledgements and UDP ownership."""

import socket
import struct
import time
from collections.abc import Iterator
from pathlib import Path

import numpy as np
import pytest
from colors import captured
from numpy.typing import NDArray

from led_protocols import LifxSender
from led_protocols._sender import Wire

RECORDED = Path(__file__).parent / "reference" / "lifx"
SERIAL = bytes.fromhex("d073d5010203")
SOURCE = 0x12345678
ACKNOWLEDGEMENT = 45


def lamp(
    leds: int,
    tile_size: tuple[int, int] | None = None,
    source_pixels: tuple[int | None, ...] | None = None,
) -> LifxSender:
    """A sender whose every LED shows the pixel of its own number, unless told."""
    return captured(
        lambda: LifxSender(
            "127.0.0.1",
            leds,
            serial=SERIAL,
            source=SOURCE,
            tile_size=tile_size,
            source_pixels=source_pixels,
        )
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
    assert b"".join(packets(sender)) == (RECORDED / f"{name}.bin").read_bytes()


def ledfx_colors(rgb: NDArray[np.uint8]) -> NDArray[np.uint16]:
    """How LedFx computed colours before this sender (numpy_rgb_to_hsbk)."""
    levels = rgb.astype(np.float32) / 255.0
    r, g, b = levels[:, 0], levels[:, 1], levels[:, 2]
    maxc = np.maximum(np.maximum(r, g), b)
    delta = maxc - np.minimum(np.minimum(r, g), b)
    s = np.zeros_like(maxc)
    np.divide(delta, maxc, out=s, where=maxc > 0)
    h = np.zeros_like(r)
    red, green, blue = ((delta > 0) & (maxc == channel) for channel in (r, g, b))
    h[red] = ((g[red] - b[red]) / delta[red]) % 6
    h[green] = (b[green] - r[green]) / delta[green] + 2
    h[blue] = (r[blue] - g[blue]) / delta[blue] + 4
    protocol = [(share * 65535).astype(np.uint16) for share in (h / 6, s, maxc)]
    return np.stack([*protocol, np.full(len(rgb), 3500, np.uint16)], axis=1)


@pytest.mark.parametrize(
    "reds", [range(first, first + 16) for first in range(0, 256, 16)]
)
def test_every_colour_is_the_one_ledfx_sent_before(reds: range) -> None:
    zones = 65535
    for red in reds:
        green, blue = np.divmod(np.arange(65536), 256)
        rgb = np.stack([np.full(65536, red), green, blue], axis=1).astype(np.uint8)
        # A strip has one zone fewer than there are colours with this red.
        for part in (rgb[:zones], rgb[1:]):
            sender = lamp(zones)
            assert sender.send(part)
            sent = b"".join(packet[44:] for packet in packets(sender))
            assert sent[: zones * 8] == ledfx_colors(part).tobytes()


def test_leds_take_their_own_pixel_or_stay_dark() -> None:
    sender = lamp(4, None, source_pixels=(2, None, 0, 2))
    red, green, blue = [255, 0, 0], [0, 255, 0], [0, 0, 255]
    sender.send(np.array([red, green, blue, red], np.uint8))
    assert colors(packets(sender)[0], 44, 4) == [
        (43690, 65535, 65535, 3500),
        (0, 0, 0, 3500),
        (0, 65535, 65535, 3500),
        (43690, 65535, 65535, 3500),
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
    settings = {"pixel_count": 2, "serial": SERIAL} | changes
    with pytest.raises(error):
        captured(lambda: LifxSender("127.0.0.1", **settings))  # type: ignore[arg-type]


def test_a_sender_without_a_number_takes_one_at_random() -> None:
    numbers = set()
    for _ in range(3):
        sender = captured(lambda: LifxSender("192.0.2.10", 1, serial=SERIAL))
        sender.send(bytes(3))
        [(packet, address)] = sender._engine.captures()
        assert address == "192.0.2.10:56700"
        numbers.add(int.from_bytes(packet[4:8], "little"))
    assert len(numbers) == 3
    assert min(numbers) > 1


def test_a_light_that_is_behind_still_gets_the_dark_picture() -> None:
    sender = lamp(128, (16, 8), source_pixels=(*range(127), None))
    frame = numbered(128)
    assert [sender.send(frame) for _ in range(3)] == [True, True, False]
    sender.close(blackout=True)
    *hidden, copy = packets(sender)[6:]
    assert [colors(packet, 46, 64) for packet in hidden] == [[(0, 0, 0, 3500)] * 64] * 2
    # It goes on counting, and the copy has no colors to clear.
    assert [packet[23] for packet in (*hidden, copy)] == [6, 7, 8]
    assert copy[24:] == packets(sender)[5][24:]


def test_a_refused_frame_leaves_the_dropped_one_before_it_to_send() -> None:
    now = 0.0
    wire = Wire(mode="capture", clock=lambda: now)
    sender, other = (
        captured(lambda: LifxSender("127.0.0.1", 1, serial=SERIAL), wire)
        for _ in range(2)
    )
    dropped = np.array([[9.5, 20, 30]])
    assert [sender.send(frame) for frame in (bytes(3), bytes(3), dropped)][2] is False
    with pytest.raises(ValueError):
        sender.send(np.array([[1, 2, np.nan]]))
    now = 9.0
    sender.service()
    sender.service()
    other.send(dropped)
    # All but the number of the packet and of its sender.
    assert [packet[24:] for packet in packets(sender)[2:]] == [packets(other)[0][24:]]


def test_a_call_once_in_an_interval_never_comes_too_early() -> None:
    now = 0.0
    wire = Wire(mode="capture", clock=lambda: now)
    sender = captured(lambda: LifxSender("127.0.0.1", 1, serial=SERIAL), wire)
    assert sender.service_interval is not None
    for calls in range(1, 6):
        while sender.send(bytes([calls, calls, calls])):  # until the light is behind
            pass
        before = len(packets(sender))
        sender.service()
        assert len(packets(sender)) == before
        # A timer is never exact.
        now += sender.service_interval * (0.97 if calls % 2 else 1.03)
        sender.service()
        assert len(packets(sender)) == before + 1


def test_a_light_that_never_answers_is_asked_again_after_a_second() -> None:
    now = 0.0
    wire = Wire(mode="capture", clock=lambda: now)
    sender = captured(lambda: LifxSender("127.0.0.1", 1, serial=SERIAL), wire)
    sent = 0
    for tick in range(300):
        now = tick / 100
        sent += sender.send(bytes(3))
    assert sent == 6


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
        "127.0.0.1",
        128,
        serial=SERIAL,
        source=SOURCE,
        tile_size=(16, 8),
        port=light.getsockname()[1],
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
