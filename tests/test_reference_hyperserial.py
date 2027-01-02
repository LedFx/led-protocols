"""What a strip on a HyperSerial board shows of AWA frames."""

import hashlib
import json
import re
from itertools import pairwise
from pathlib import Path
from typing import TypedDict, cast

import pytest
from colors import DTYPES, ORDERS, WHITE_MODES, expected, frame_of
from hypothesis import assume, given, settings
from hypothesis import strategies as st
from reference.hyperserial.record import STRIPS, frame, record
from reference.hyperserial.simulator import Board, HyperSerial, Strip, sent_order
from reference.original import build

from led_protocols._sender import ColorOrder
from led_protocols.encoders import AwaCalibration, encode_awa

TESTS = Path(__file__).parent
HYPERSERIAL = TESTS / "reference" / "hyperserial"
PAGE = TESTS.parent / "docs" / "protocols" / "awa.md"


class Recording(TypedDict):
    sent: dict[str, list[str]]
    shown: dict[str, dict[str, list[list[int | str]]]]


RECORDING = cast(
    Recording, json.loads((HYPERSERIAL / "recording.json").read_text(encoding="utf-8"))
)
FIRMWARES = [
    cast(tuple[Board, Strip], tuple(name.split(", "))) for name in RECORDING["shown"]
]


def recorded(light: HyperSerial, pieces: list[bytes]) -> list[list[int | str]]:
    """After each piece, what record.py writes down of the firmware."""
    result: list[list[int | str]] = []
    for piece in pieces:
        light.receive(piece)
        wire = light.wire.hex()
        if len(wire) > 1000:
            wire = "sha256 " + hashlib.sha256(light.wire).hexdigest()
        result.append([light.frames, len(light.said), wire])
    return result


def levels_of(light: HyperSerial) -> bytes:
    return b"".join(bytes(led) for led in light.leds)


@pytest.mark.parametrize(("board", "strip"), FIRMWARES)
def test_the_simulator_did_what_the_firmware_did(board: Board, strip: Strip) -> None:
    for name, pieces in RECORDING["sent"].items():
        light = HyperSerial(board, strip)
        assert (
            recorded(light, [bytes.fromhex(piece) for piece in pieces])
            == RECORDING["shown"][f"{board}, {strip}"][name]
        ), name


@pytest.fixture(scope="module", params=STRIPS)
def firmware(
    request: pytest.FixtureRequest, tmp_path_factory: pytest.TempPathFactory
) -> tuple[Strip, Path]:
    """The ESP32's own code for a strip, built for this computer."""
    strip = cast(Strip, request.param)
    shim = HYPERSERIAL / "shim"
    options = ["-std=c++17", '-DFIRMWARE="../original/main.cpp"', *STRIPS[strip]]
    options += ["-DSERIALCOM_SPEED=2000000", "-DDATA_PIN=3", "-DCLOCK_PIN=2"]
    folder = tmp_path_factory.mktemp("hyperserial")
    return strip, build([shim / "main.cpp"], folder, include=[shim], options=options)


@st.composite
def streams(draw: st.DrawFn) -> list[bytes]:
    """Frames of a few LEDs, some of them broken, cut into any pieces."""
    stream = bytearray()
    for _ in range(draw(st.integers(1, 4))):
        kind = draw(st.sampled_from(["wa", "wA", "Wa", "WA", "da"]))
        count = draw(st.integers(1, 4)) * (4 if kind[0] == "W" else 3)
        levels = draw(st.binary(min_size=count, max_size=count))
        white = draw(st.binary(min_size=4, max_size=4)) if kind[1] == "A" else b""
        sent = bytearray(frame(levels, kind, white))
        if draw(st.booleans()):
            at = draw(st.integers(0, len(sent) - 1))
            sent[at : at + draw(st.integers(0, 3))] = draw(st.binary(max_size=3))
        stream += sent
    cuts = draw(st.lists(st.integers(0, len(stream)), max_size=4))
    ends = [0, *sorted(cuts), len(stream)]
    return [bytes(stream[a:b]) for a, b in pairwise(ends)]


@given(pieces=streams())
@settings(max_examples=150)
def test_the_simulator_does_what_the_firmware_does(
    firmware: tuple[Strip, Path], pieces: list[bytes]
) -> None:
    strip, program = firmware
    light = HyperSerial("ESP32", strip)
    assert recorded(light, pieces) == record(program, pieces)


def test_the_firmware_itself_shows_the_most_leds(
    firmware: tuple[Strip, Path],
) -> None:
    strip, program = firmware
    levels = frame_of(4096, "uint8")
    sent = [
        encode_awa(levels, color_order="GRB"),
        encode_awa(levels, color_order="GRB", calibration=AwaCalibration(9, 8, 7, 6)),
        encode_awa(levels, color_order="GRB"),
    ]
    light = HyperSerial("ESP32", strip)
    assert recorded(light, sent) == record(program, sent)
    assert light.frames == 3


def test_it_says_why_it_refuses() -> None:
    good = frame(bytes([1, 2, 3, 4, 5, 6]))
    light = HyperSerial()
    light.receive(b"Ada" + good[3:])
    light.receive(good[:5] + b"\0")
    light.receive(frame(bytes(4097 * 3))[:6])
    for at in (-3, -2, -1):
        broken = bytearray(good)
        broken[at] ^= 1
        light.receive(bytes(broken))
    assert light.refused == [
        "the header isn't one of AWA",
        "the LED count doesn't match its check",
        "more than 4096 LEDs",
        "the first check byte is wrong",
        "the second check byte is wrong",
        "the third check byte is wrong",
    ]
    assert light.leds == []


def order_for(board: Board, strip: Strip, chip_order: str) -> ColorOrder:
    """The color order for LEDs that take red, green and blue in ``chip_order``."""
    firmware = sent_order(board, strip).strip("LW")
    order = "".join(chip_order[firmware.index(color)] for color in "RGB")
    return next(known for known in ORDERS if known == order)


@given(
    firmware=st.sampled_from(FIRMWARES),
    chip_order=st.sampled_from(ORDERS),
    pixels=st.sampled_from((1, 2, 85, 86, 256, 257, 4095, 4096)) | st.integers(1, 4096),
    dtype=st.sampled_from(DTYPES),
    first=st.integers(0, 255),
)
@settings(max_examples=150)
def test_each_strip_shows_the_colors_of_the_frame(
    firmware: tuple[Board, Strip], chip_order: str, pixels: int, dtype: str, first: int
) -> None:
    board, strip = firmware
    levels = frame_of(pixels, dtype, first)
    light = HyperSerial(board, strip, chip_order)
    white = "Zero" if strip.startswith("SK6812") else "None"
    order = order_for(board, strip, chip_order)
    light.receive(encode_awa(levels, color_order=order, white_mode=WHITE_MODES[white]))
    assert b"".join(bytes(led[:3]) for led in light.leds) == expected(
        levels, "RGB", "None"
    )
    # Dark white LEDs, or an APA102 at its full brightness.
    fourth = {"Zero": {(0,)}, "None": {(31,)} if strip == "APA102" else {()}}[white]
    assert {led[3:] for led in light.leds} == fourth
    assert not light.refused


def test_the_page_says_which_order_to_choose() -> None:
    rows = re.findall(
        r"^\| ([RGB]{3}) \| `(.+)` \|$", PAGE.read_text("utf-8"), re.MULTILINE
    )
    strips: list[tuple[Board, Strip]] = [
        ("ESP32", "WS281x"),
        ("ESP32", "APA102"),
        ("ESP32", "WS2801"),
        ("Pico", "WS2801"),
    ]
    assert [order for order, _ in rows] == list(ORDERS)
    for chip_order, choices in rows:
        assert choices.split("` | `") == [order_for(*s, chip_order) for s in strips]
    for board, strip in FIRMWARES:
        same = ("ESP32", "WS281x") if strip.startswith("SK6812") else ("ESP32", strip)
        if strip != "WS2801" or board != "Pico":
            assert order_for(board, strip, "RGB") == order_for(*same, "RGB")


@pytest.mark.parametrize("board", ["ESP32", "ESP8266", "Pico"])
@pytest.mark.parametrize("dtype", DTYPES)
@pytest.mark.parametrize("white", ["Zero", "Brighter", "Accurate"])
def test_the_white_leds_show_the_white_of_the_sender(
    board: Board, dtype: str, white: str
) -> None:
    levels = frame_of(300, dtype)
    for order in ORDERS:
        light = HyperSerial(board, "SK6812 neutral")
        light.receive(
            encode_awa(levels, color_order=order, white_mode=WHITE_MODES[white])
        )
        assert levels_of(light) == expected(levels, order, white)


@pytest.mark.parametrize("dtype", DTYPES)
@pytest.mark.parametrize("pixels", [1, 2, 300, 4096])
def test_a_frame_can_bring_its_white(pixels: int, dtype: str) -> None:
    levels = frame_of(pixels * 4, dtype).reshape(-1)[: pixels * 4].reshape(pixels, 4)
    light = HyperSerial("ESP32", "SK6812 neutral")
    for order in ORDERS:
        light.receive(encode_awa(levels, color_order=order, white_mode="given"))
        assert levels_of(light) == b"".join(
            expected(led[None, :3], order, "None") + bytes([int(led[3])])
            for led in levels
        )
    assert not light.refused


@pytest.mark.parametrize("strip", ["WS281x", "WS2801"])
def test_only_firmware_with_four_channels_takes_a_white_mode(strip: Strip) -> None:
    light = HyperSerial("ESP32", strip)
    light.receive(encode_awa(bytes([1, 2, 3]), color_order="RGB", white_mode="zero"))
    assert light.refused == ["the header isn't one of AWA"]


@pytest.mark.parametrize("board", ["ESP32", "ESP8266", "Pico"])
def test_a_calibration_holds_from_the_next_frame_on(board: Board) -> None:
    light = HyperSerial(board, "SK6812 cold")
    levels = bytes([100, 150, 200])
    light.receive(encode_awa(levels, color_order="RGB"))
    before = light.leds
    calibration = AwaCalibration(gain=51, red=255, green=255, blue=255)
    light.receive(encode_awa(levels, color_order="RGB", calibration=calibration))
    assert light.leds == before
    for _ in range(2):
        light.receive(encode_awa(levels, color_order="RGB"))
        assert light.leds == [(0, 50, 100, 20)]
    assert not light.refused


@given(
    pixels=st.integers(1, 300),
    first=st.integers(0, 255),
    white=st.binary(min_size=4, max_size=4),
)
def test_the_bytes_are_those_of_hyperhdr(pixels: int, first: int, white: bytes) -> None:
    levels = frame_of(pixels, "uint8", first)
    three, four = expected(levels, "RGB", "None"), expected(levels, "RGB", "Brighter")
    calibration = AwaCalibration(*white)
    assert encode_awa(levels, color_order="RGB") == frame(three)
    assert encode_awa(levels, color_order="RGB", calibration=calibration) == frame(
        three, "wA", white
    )
    assert encode_awa(levels, color_order="RGB", white_mode="brighter") == frame(
        four, "Wa"
    )


@given(
    levels=st.binary(min_size=3, max_size=840),
    at=st.integers(0, 10_000),
    change=st.integers(1, 255),
)
@settings(max_examples=400)
def test_a_broken_byte_shows_nothing(levels: bytes, at: int, change: int) -> None:
    levels = levels[: len(levels) // 3 * 3]
    good = encode_awa(levels, color_order="RGB")
    # It may look like a header, also among the check bytes: BA 51 6E has "Aw" there.
    assume(b"A" not in good[1:])
    at %= len(good)
    broken = bytearray(good)
    broken[at] ^= change
    light = HyperSerial("ESP32")
    light.receive(bytes(broken))
    # The sums are modulo 255, so 0 and 255 are the same to the first two. To the third
    # they are where the place, modulo 256, is 0 or 255.
    unseen = change == 255 and good[at] in (0, 255) and (at - 6) % 256 in (0, 255)
    assert light.frames == int(unseen and 6 <= at < len(good) - 3)
    light.receive(good + good)
    assert levels_of(light) == levels


@given(
    counts=st.lists(st.integers(1, 20), min_size=1, max_size=5),
    size=st.integers(1, 70),
    lost=st.integers(0, 9),
)
def test_a_stream_comes_in_any_pieces(counts: list[int], size: int, lost: int) -> None:
    frames = [
        encode_awa(frame_of(count, "uint8", count), color_order="RGB")
        for count in counts
    ]
    stream = b"".join(frames)
    light = HyperSerial()
    for start in range(0, len(stream), size):
        light.receive(stream[start : start + size])
    assert light.frames == len(frames)
    assert levels_of(light) == frames[-1][6:-3]
    if lost:
        # A frame that isn't sent to its end takes the next one with it, never two.
        gray = encode_awa(bytes([7] * 30), color_order="RGB")
        light.receive(gray[:-lost] + gray + gray)
        assert levels_of(light) == bytes([7] * 30)
