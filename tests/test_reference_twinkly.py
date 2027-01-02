"""What a Twinkly light shows in its real-time mode."""

import numpy as np
import pytest
from colors import DTYPES, captured, frame_of, sent, shown
from reference.twinkly.simulator import TwinklyLight

from led_protocols import TwinklySender
from led_protocols.twinkly import LedProfile

TOKEN = bytes(range(1, 9))


def twinkly(
    version: int,
    pixels: int,
    led_profile: LedProfile = "RGB",
    source_pixels: tuple[int, ...] | None = None,
) -> TwinklySender:
    return captured(
        lambda: TwinklySender(
            "127.0.0.1",
            pixels,
            token=TOKEN,
            version=version,
            led_profile=led_profile,
            source_pixels=source_pixels,
        )
    )


@pytest.mark.parametrize("dtype", DTYPES)
@pytest.mark.parametrize(
    "version,pixels",
    [
        (1, 1),
        (1, 105),
        (1, 255),
        (2, 1),
        (2, 400),
        (3, 1),
        (3, 300),
        (3, 301),
        (3, 1000),
    ],
)
def test_a_light_shows_every_led(version: int, pixels: int, dtype: str) -> None:
    light = TwinklyLight(pixels, 3, version, TOKEN)
    sender = twinkly(version, pixels)
    for number in range(3):
        before = len(sent(sender))
        frame = frame_of(pixels, dtype, number)
        sender.send(frame)
        for packet in sent(sender)[before:]:
            light.receive(packet)
        assert light.leds == [led[:3] for led in shown(frame)]
    assert not light.refused


@pytest.mark.parametrize("version,pixels", [(1, 210), (2, 210), (3, 225), (3, 226)])
def test_a_light_with_white_leds(version: int, pixels: int) -> None:
    light = TwinklyLight(pixels, 4, version, TOKEN)
    sender = twinkly(version, pixels, "RGBW")
    frame = np.arange(pixels * 4).reshape(pixels, 4) * 71 % 256
    sender.send(frame.astype(np.uint8))
    for packet in sent(sender):
        light.receive(packet)
    assert light.leds == [tuple(led) for led in frame.tolist()]
    assert not light.refused


def test_leds_in_another_order_than_the_pixels() -> None:
    light = TwinklyLight(4, 3, 3, TOKEN)
    sender = twinkly(3, 2, source_pixels=(1, 1, 0, 1))
    sender.send(bytes([1, 2, 3, 4, 5, 6]))
    light.receive(sent(sender)[0])
    assert light.leds == [(4, 5, 6), (4, 5, 6), (1, 2, 3), (4, 5, 6)]


@pytest.mark.parametrize(
    "version,pixels,led_profile,sizes",
    [
        (1, 105, "RGB", [10 + 315]),
        (2, 210, "RGBW", [10 + 840]),
        (3, 750, "RGB", [12 + 900, 12 + 900, 12 + 450]),
    ],
)
def test_the_sizes_of_the_document(
    version: int, pixels: int, led_profile: LedProfile, sizes: list[int]
) -> None:
    sender = twinkly(version, pixels, led_profile)
    sender.send(bytes(pixels * len(led_profile)))
    assert [len(packet) for packet in sent(sender)] == sizes


@pytest.mark.parametrize("version", [1, 2, 3])
def test_the_simulator_refuses_broken_packets(version: int) -> None:
    light, sender = TwinklyLight(5, 3, version, TOKEN), twinkly(version, 5)
    sender.send(bytes(range(1, 16)))
    packet = sent(sender)[0]
    for at, reason in ((0, f"version {version ^ 128}"), (1, "token"), (9, "header")):
        broken = bytearray(packet)
        broken[at] ^= 128
        light.receive(bytes(broken))
        assert light.refused[-1] == reason
    light.receive(packet[:-1])
    light.receive(packet[:9])
    assert light.refused[-2:] == ["length", "no header"]
    sender.set_token(bytes(8))
    sender.send(bytes(range(1, 16)))
    light.receive(sent(sender)[-1])
    assert light.refused[-1] == "token"
    assert light.leds == [(0, 0, 0)] * 5
    light.receive(packet)
    assert light.leds[0] == (1, 2, 3)
