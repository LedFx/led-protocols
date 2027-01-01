"""What LIFX strips and tiles show."""

import socket
import time
from pathlib import Path

import pytest
from colors import DTYPES, frame_of, sent, shown
from reference.lifx.simulator import DARK, LifxLight

from led_protocols import LifxSender

RECORDED = Path(__file__).parent / "reference" / "lifx"
SERIAL = bytes.fromhex("d073d5010203")
SHAPES = [
    (1, None),
    (82, None),
    (83, None),
    (300, None),
    (64, (8, 8)),
    (320, (8, 8)),
    (30, (5, 6)),
    (128, (16, 8)),
    (256, (16, 8)),
    (130, (13, 10)),
]


def lifx(leds: int, tile_size: tuple[int, int] | None) -> LifxSender:
    return LifxSender._test_sender(
        serial=SERIAL,
        source=0x12345678,
        tile_size=tile_size,
        pixel_count=leds,
        source_pixels=tuple(range(leds)),
    )


@pytest.mark.parametrize("dtype", DTYPES)
@pytest.mark.parametrize("leds,tile_size", SHAPES)
def test_a_light_shows_every_led(
    leds: int, tile_size: tuple[int, int] | None, dtype: str
) -> None:
    light = LifxLight(leds, SERIAL, tile_size)
    for number in range(2):
        # A new sender, since this one waits for the answer to its frames.
        sender = lifx(leds, tile_size)
        frame = frame_of(leds, dtype, number)
        assert sender.send(frame)
        answers = [light.receive(packet) for packet in sent(sender)]
        assert light.leds == [led[:3] for led in shown(frame)]
        assert sum(answer is not None for answer in answers) == 1
    assert not light.refused


def test_every_level_comes_back() -> None:
    """Gray, one color, and a mix, which go through hue, saturation and brightness."""
    for made in (
        bytes(level for level in range(256) for _ in range(3)),
        bytes(level * part for level in range(256) for part in (1, 0, 0)),
        bytes(part for level in range(256) for part in (level, 255 - level, 128)),
    ):
        light, sender = LifxLight(256, SERIAL), lifx(256, None)
        sender.send(made)
        for packet in sent(sender):
            light.receive(packet)
        assert b"".join(map(bytes, light.leds)) == made


def test_a_large_tile_changes_at_once() -> None:
    light, sender = LifxLight(128, SERIAL, (16, 8)), lifx(128, (16, 8))
    sender.send(bytes([9] * 384))
    *hidden, last = sent(sender)
    for packet in hidden:
        light.receive(packet)
        assert light.colors == [DARK] * 128
    light.receive(last)
    assert light.leds == [(9, 9, 9)] * 128


@pytest.mark.parametrize(
    "name,leds,tile_size",
    [
        ("strip-100", 100, None),
        ("strip-300", 300, None),
        ("tiles-2x8x8", 128, (8, 8)),
        ("ceiling-16x8", 128, (16, 8)),
        ("ceilings-2x16x8", 256, (16, 8)),
        ("candle-5x6", 30, (5, 6)),
    ],
)
def test_the_simulator_shows_what_lifx_async_sends(
    name: str, leds: int, tile_size: tuple[int, int] | None
) -> None:
    light = LifxLight(leds, SERIAL, tile_size)
    data = (RECORDED / f"{name}.bin").read_bytes()
    while data:
        size = int.from_bytes(data[:2], "little")
        light.receive(data[:size])
        data = data[size:]
    levels = [i * 89 % 256 for i in range(leds * 3)]
    assert [level for led in light.leds for level in led] == levels
    assert not light.refused


def test_a_light_that_answers_paces_the_sender() -> None:
    light = LifxLight(100, SERIAL)
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as receiver:
        receiver.bind(("127.0.0.1", 0))
        receiver.settimeout(5)
        sender = LifxSender(
            destination="127.0.0.1",
            port=receiver.getsockname()[1],
            serial=SERIAL,
            source=77,
            tile_size=None,
            pixel_count=100,
            source_pixels=tuple(range(100)),
        )
        try:
            frame = frame_of(100, "uint8")
            # Two frames may wait for their answer. The next one is dropped.
            assert [sender.send(frame) for _ in range(3)] == [True, True, False]
            answered = 0
            for _ in range(4):
                packet, address = receiver.recvfrom(2048)
                if answer := light.receive(packet):
                    receiver.sendto(answer, address)
                    answered += 1
            assert answered == 2
            # The answers are on their way through the system.
            give_up_at = time.monotonic() + 0.5
            while not sender.send(frame):
                assert time.monotonic() < give_up_at, "the answers didn't count"
                time.sleep(0.001)
        finally:
            sender.close()
    assert light.leds == [led[:3] for led in shown(frame)]


def test_the_answer_names_the_packet() -> None:
    light, sender = LifxLight(5, SERIAL), lifx(5, None)
    sender.send(bytes(15))
    packet = bytearray(sent(sender)[0])
    packet[23] = 200
    answer = light.receive(bytes(packet))
    assert answer == (
        bytes.fromhex("24000014 78563412 d073d5010203 0000")
        + bytes(7)
        + bytes([200])
        + bytes(8)
        + bytes([45, 0, 0, 0])
    )


def test_the_simulator_refuses_broken_packets() -> None:
    light, sender = LifxLight(5, SERIAL), lifx(5, None)
    sender.send(bytes([9] * 15))
    packet = sent(sender)[0]
    for at, reason in (
        (0, "size"),
        (3, "protocol"),
        (8, "serial"),
        (32, "message 511"),
    ):
        broken = bytearray(packet)
        broken[at] ^= 1
        assert light.receive(bytes(broken)) is None
        assert light.refused[-1] == reason
    light.receive(packet[:35])
    assert light.refused[-1] == "no header"
    short = len(packet) - 8
    light.receive(short.to_bytes(2, "little") + packet[2:short])
    assert light.refused[-1] == "payload"
    assert light.colors == [DARK] * 5
