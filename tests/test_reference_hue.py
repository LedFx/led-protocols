"""What the lights of a Hue entertainment area show."""

from pathlib import Path

import pytest
from colors import DTYPES, frame_of, shown
from reference.hue.simulator import HueArea

from led_protocols.encoders import encode_hue

RECORDED = Path(__file__).parent / "reference" / "hue" / "recorded.txt"
AREA = "12345678-1234-1234-1234-123456789abc"


@pytest.mark.parametrize("dtype", DTYPES)
@pytest.mark.parametrize("pixels", [1, 2, 10, 20])
def test_every_channel_gets_its_color(pixels: int, dtype: str) -> None:
    channels = tuple(range(pixels))[::-1]
    area = HueArea(channels)
    for number in range(3):
        frame = frame_of(pixels, dtype, number)
        area.receive(
            encode_hue(frame, channels, entertainment_id=AREA, sequence=number)
        )
        assert area.leds == [led[:3] for led in shown(frame)]
    assert [message[:2] for message in area.messages] == [
        (number, AREA.encode()) for number in range(3)
    ]
    assert not area.refused


def test_a_message_has_at_most_twenty_channels() -> None:
    for count in (21, 40, 256):
        with pytest.raises(ValueError, match=f"at most 20 channels, not {count}"):
            encode_hue(bytes(count * 3), tuple(range(count)), entertainment_id=AREA)
    area = HueArea(range(21))
    twenty = encode_hue(bytes([9] * 60), tuple(range(20)), entertainment_id=AREA)
    area.receive(twenty + bytes([20] + [9] * 6))
    assert area.refused == ["more than 20 channels"]
    assert area.leds == [(0, 0, 0)] * 21


def test_the_levels_fill_sixteen_bits() -> None:
    area = HueArea([0])
    area.receive(
        encode_hue(bytes([0, 1, 255]), (0,), entertainment_id=AREA, sequence=0)
    )
    assert area.channels[0] == (0, 0x0101, 0xFFFF)


def test_a_damaged_message_is_dropped_and_the_next_one_shows() -> None:
    area = HueArea([0, 1])
    first, second = (
        encode_hue(bytes([level] * 6), (0, 1), entertainment_id=AREA, sequence=level)
        for level in (1, 2)
    )
    area.receive(first[:-3] + second)
    assert area.refused == ["length"]
    assert area.leds == [(2, 2, 2)] * 2


def test_a_message_cut_anywhere_and_another_color_space() -> None:
    message = encode_hue(bytes([1, 2, 3]), (0,), entertainment_id=AREA, sequence=9)
    message = message[:53] + bytes([1, 128, 2, 128, 3, 128])
    for cut in range(1, len(message)):
        area = HueArea([0])
        area.receive(b"noise" + message[:cut])
        area.receive(message[cut:])
        # At 52 the first half is a whole message that has no channel.
        assert area.leds == [(0, 0, 0) if cut == 52 else (1, 2, 3)]
    area = HueArea([0])
    area.receive(message[:14] + b"\1" + message[15:])
    assert area.leds == [(0, 0, 0)] and area.refused == ["color space"]


def test_the_simulator_finds_what_diyhue_finds() -> None:
    lines = RECORDED.read_text(encoding="ascii").splitlines()
    for line in lines:
        pieces, found = line.split("=")
        area = HueArea([])
        for piece in pieces.split():
            area.receive(bytes.fromhex(piece))
        messages = [
            f"{sequence};{name.hex()};"
            + ",".join(":".join(map(str, channel)) for channel in channels)
            for sequence, name, channels in area.messages
        ]
        assert messages == found.split()
    assert len(lines) > 40
