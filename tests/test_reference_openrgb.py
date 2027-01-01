"""What the devices behind OpenRGB's server show."""

import struct

import pytest
from colors import DTYPES, frame_of, shown
from reference.openrgb.simulator import OpenRgbServer

from led_protocols.encoders import encode_openrgb


@pytest.mark.parametrize("dtype", DTYPES)
@pytest.mark.parametrize("pixels", [1, 2, 255, 256, 257, 1000])
def test_a_device_lights_every_led(pixels: int, dtype: str) -> None:
    server = OpenRgbServer([3, pixels, 4])
    for number in range(3):
        frame = frame_of(pixels, dtype, number)
        server.receive(encode_openrgb(frame, 1))
        assert server.devices[1] == [led[:3] for led in shown(frame)]
    assert server.devices[0] + server.devices[2] == [(0, 0, 0)] * 7
    assert not server.refused


def test_a_device_with_as_many_leds_as_fit_the_count() -> None:
    server = OpenRgbServer([65535])
    frame = frame_of(65535, "uint8")
    server.receive(encode_openrgb(frame, 0))
    assert b"".join(map(bytes, server.leds)) == frame.tobytes()


def test_frames_in_pieces_and_two_at_once() -> None:
    server = OpenRgbServer([50])
    stream = b"".join(encode_openrgb(frame_of(50, "uint8", i), 0) for i in range(4))
    for start in range(0, len(stream), 37):
        server.receive(stream[start : start + 37])
    assert server.leds == [led[:3] for led in shown(frame_of(50, "uint8", 3))]
    assert not server.refused


def test_fewer_colors_than_leds_leave_the_rest() -> None:
    server = OpenRgbServer([3])
    server.receive(encode_openrgb(bytes([9] * 9), 0))
    server.receive(encode_openrgb(bytes([1, 2, 3]), 0))
    assert server.leds == [(1, 2, 3), (9, 9, 9), (9, 9, 9)]


@pytest.mark.parametrize(
    "at,value,reason",
    [
        (4, 1, "device 1"),
        (8, 1051, "request 1051"),
        (16, 13, "size"),
        (20, 3 | 0xFFFF0000, "fewer colors than it says"),
    ],
)
def test_the_simulator_refuses_what_the_server_refuses(
    at: int, value: int, reason: str
) -> None:
    server = OpenRgbServer([2])
    packet = bytearray(encode_openrgb(bytes([1, 2, 3, 4, 5, 6]), 0))
    struct.pack_into("<I", packet, at, value)
    server.receive(bytes(packet))
    assert server.refused == [reason]
    assert server.leds == [(0, 0, 0)] * 2
    server.receive(encode_openrgb(bytes([1, 2, 3]), 0))
    assert server.leds[0] == (1, 2, 3)


def test_more_colors_than_leds_are_all_refused() -> None:
    server = OpenRgbServer([2])
    server.receive(encode_openrgb(bytes(range(1, 10)), 0))
    assert server.refused == ["more colors than LEDs"]
    assert server.leds == [(0, 0, 0)] * 2


@pytest.mark.parametrize(
    "start,reason", [(b"ORGb", "magic"), (b"ORGB" + b"\xff" * 12, "too large")]
)
def test_the_server_closes_a_broken_connection(start: bytes, reason: str) -> None:
    server = OpenRgbServer([1])
    server.receive(start)
    server.receive(encode_openrgb(bytes([1, 2, 3]), 0))
    assert server.closed and server.refused == [reason]
    assert server.leds == [(0, 0, 0)]
