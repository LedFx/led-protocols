"""What lights show that read Adalight from a serial port."""

import random
import subprocess
from collections.abc import Iterator
from pathlib import Path

import pytest
from colors import DTYPES, ORDERS, expected, frame_of, shown
from reference.adalight.simulator import LedStream
from reference.original import build
from reference.wled.simulator import MODE_ADALIGHT, OWN_COLOR, SERIAL_PORT, Wled

from led_protocols.encoders import encode_adalight

REFERENCE = Path(__file__).parent / "reference"


def levels_of(light: LedStream) -> bytes:
    return b"".join(bytes(led) for led in light.leds)


def pieces(stream: bytes, chance: random.Random) -> Iterator[bytes]:
    """The bytes as a serial port may hand them over."""
    while stream:
        size = chance.choice((1, 2, 7, 64, 4096))
        yield stream[:size]
        stream = stream[size:]


@pytest.mark.parametrize("dtype", DTYPES)
@pytest.mark.parametrize("pixels", [1, 2, 255, 256, 257, 1000])
def test_ledstream_lights_every_led(pixels: int, dtype: str) -> None:
    for order in ORDERS:
        light = LedStream(pixels)
        for number in range(3):
            frame = frame_of(pixels, dtype, number)
            light.receive(encode_adalight(frame, color_order=order))
            assert levels_of(light) == expected(frame, order, "None")
        assert not light.refused


def test_ledstream_takes_as_many_leds_as_fit_the_count() -> None:
    light = LedStream(65536)
    frame = frame_of(65536, "uint8")
    light.receive(encode_adalight(frame, color_order="RGB"))
    assert levels_of(light) == frame.tobytes()


def test_ledstream_finds_the_next_frame_after_noise() -> None:
    light = LedStream(5)
    first, second = (
        encode_adalight(frame_of(5, "uint8", number), color_order="RGB")
        for number in (0, 1)
    )
    broken = bytearray(first)
    broken[5] ^= 1
    light.receive(b"noise" + bytes(broken) + second)
    assert levels_of(light) == frame_of(5, "uint8", 1).tobytes()
    assert "checksum" in light.refused


def test_ledstream_goes_dark_without_data() -> None:
    light = LedStream(5)
    frame = encode_adalight(frame_of(5, "uint8"), color_order="RGB")
    light.receive(frame)
    light.wait(14.9)
    assert levels_of(light) == frame[6:]
    light.wait(0.2)
    assert levels_of(light) == bytes(15)


@pytest.mark.parametrize("dtype", DTYPES)
@pytest.mark.parametrize("pixels", [1, 2, 256, 257, 1000])
def test_wled_lights_every_led(pixels: int, dtype: str) -> None:
    for order in ORDERS:
        light = Wled(pixels, port=SERIAL_PORT)
        light.receive(encode_adalight(frame_of(pixels, dtype, 7), color_order=order))
        for number in range(3):
            frame = frame_of(pixels, dtype, number)
            light.receive(encode_adalight(frame, color_order=order))
            assert light.leds == shown(frame, order)
        assert light.mode == MODE_ADALIGHT and not light.refused


def test_the_first_frame_only_wakes_wled() -> None:
    light = Wled(3, port=SERIAL_PORT)
    frame = encode_adalight(frame_of(3, "uint8"), color_order="RGB")
    assert light.leds == [OWN_COLOR] * 3
    light.receive(frame)
    assert light.leds == [(0, 0, 0, 0)] * 3
    light.receive(frame)
    assert light.leds == shown(frame_of(3, "uint8"))
    light.wait(2.6)
    assert light.leds == [OWN_COLOR] * 3


def stream_of(chance: random.Random) -> bytes:
    """Frames, some broken, with noise between them. It has no command of WLED's."""
    made = bytearray()
    for number in range(40):
        pixels = chance.choice((1, 2, 3, 20, 90, 300))
        frame = bytearray(
            encode_adalight(frame_of(pixels, "uint8", number), color_order="RGB")
        )
        if chance.random() < 0.3:
            # Small counts only, or the rest of the stream would be one frame.
            frame[chance.choice((0, 1, 2, 4, 5))] = chance.choice((1, 65, 97, 100))
        made += frame
        if chance.random() < 0.4:
            made += bytes(chance.choices(b"Adax\0\1\xff", k=chance.randrange(9)))
    return bytes(made)


@pytest.fixture(scope="module")
def sketch(tmp_path_factory: pytest.TempPathFactory) -> Path:
    shim = REFERENCE / "adalight" / "shim"
    return build(
        [shim / "main.cpp"],
        tmp_path_factory.mktemp("adalight"),
        include=[shim],
        # As on an Arduino. The sketch counts a char down to below zero, and on ARM
        # Linux, where a char has no sign, it would never end.
        options=["-std=c++17", "-fsigned-char"],
    )


@pytest.mark.parametrize("seed", range(20))
def test_the_simulator_does_what_the_sketch_does(sketch: Path, seed: int) -> None:
    chance = random.Random(seed)
    stream = stream_of(chance)
    answer = subprocess.run(
        [sketch], input=stream, capture_output=True, check=True, timeout=60
    )
    *frames, end = answer.stdout.decode().splitlines()
    light = LedStream(1)
    for piece in pieces(stream, chance):
        light.receive(piece)
    assert [frame.hex() for frame in light.frames] == frames
    assert end == "dark" and len(frames) > 20
