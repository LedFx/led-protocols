"""Twinkly's real-time datagrams, its limits, the token and UDP ownership.

The expected bytes follow the published description
(https://xled-docs.readthedocs.io/en/latest/protocol_details.html, not by Twinkly). The version 3
sizes and header are also those of a captured 750 LED tree, and the RGBW order
that of a traced 250 LED string (https://github.com/scrool/xled/issues/51).
"""

import socket
from ipaddress import IPv4Address

import numpy as np
import pytest
from busy_engine import assert_waits_without_the_gil
from colors import captured
from numpy.typing import NDArray

from led_protocols import TwinklySender
from led_protocols._sender import Wire
from led_protocols.twinkly import LedProfile

TOKEN = bytes.fromhex("a1a2a3a4a5a6a7a8")
OTHER_TOKEN = bytes.fromhex("b1b2b3b4b5b6b7b8")
# For each byte of an LED on the wire, its channel of the frame.
ON_THE_WIRE: dict[LedProfile, tuple[int, ...]] = {
    "RGB": (0, 1, 2),
    "RGBW": (3, 0, 1, 2),
}


def strip(version: int, leds: int, led_profile: LedProfile = "RGB") -> TwinklySender:
    """A sender whose every LED shows the pixel of its own number."""
    return captured(
        lambda: TwinklySender(
            "127.0.0.1", leds, token=TOKEN, version=version, led_profile=led_profile
        )
    )


def packets(sender: TwinklySender) -> list[bytes]:
    return [packet for packet, _ in sender._engine.captures()]


def numbered(pixels: int, channels: int) -> NDArray[np.uint8]:
    """A frame in which neighbouring channels and pixels differ."""
    return (
        (np.arange(pixels * channels) * 7 % 251).astype(np.uint8).reshape(-1, channels)
    )


@pytest.mark.parametrize(
    ("version", "expected"),
    [
        (1, "01 a1a2a3a4a5a6a7a8 02 112233 445566"),
        (2, "02 a1a2a3a4a5a6a7a8 00 112233 445566"),
        (3, "03 a1a2a3a4a5a6a7a8 0000 00 112233 445566"),
    ],
)
def test_the_documented_datagram_of_each_version(version: int, expected: str) -> None:
    sender = strip(version, 2)
    sender.send(bytes.fromhex("112233445566"))
    assert packets(sender) == [bytes.fromhex(expected)]


def test_white_goes_out_first() -> None:
    sender = strip(3, 3, "RGBW")
    # A white, a red and a mixed pixel, as R, G, B, W.
    sender.send(np.array([[0, 0, 0, 255], [255, 0, 0, 0], [1, 2, 3, 4]], np.uint8))
    assert packets(sender)[0][12:] == bytes.fromhex("ff000000 00ff0000 04010203")


@pytest.mark.parametrize(
    ("leds", "led_profile", "sizes"),
    [
        (750, "RGB", [912, 912, 462]),
        (250, "RGBW", [912, 112]),
        (300, "RGB", [912]),
        (301, "RGB", [912, 15]),
        (225, "RGBW", [912]),
        (1200, "RGBW", [912] * 5 + [312]),
    ],
)
def test_a_version_3_frame_is_cut_into_numbered_fragments(
    leds: int, led_profile: LedProfile, sizes: list[int]
) -> None:
    sender = strip(3, leds, led_profile)
    frame = numbered(leds, len(led_profile))
    sender.send(frame)
    sent = packets(sender)
    assert [len(packet) for packet in sent] == sizes
    assert [packet[:12] for packet in sent] == [
        b"\x03" + TOKEN + bytes([0, 0, i]) for i in range(len(sizes))
    ]
    levels = frame[:, ON_THE_WIRE[led_profile]].tobytes()
    assert b"".join(packet[12:] for packet in sent) == levels


def test_the_last_fragment_number_a_byte_can_hold() -> None:
    sender = strip(3, 76800)
    sender.send(bytes(76800 * 3))
    sent = packets(sender)
    assert len(sent) == 256
    assert sent[-1][9:12] == bytes([0, 0, 255])


@pytest.mark.parametrize("led_profile", ON_THE_WIRE)
def test_leds_take_their_own_pixel_which_may_repeat_or_be_skipped(
    led_profile: LedProfile,
) -> None:
    source_pixels = tuple(led * 389 % 1000 // 2 for led in range(700))
    assert len(set(source_pixels)) < 700
    assert not set(range(1024)) <= set(source_pixels)
    sender = captured(
        lambda: TwinklySender(
            "127.0.0.1",
            1024,
            token=TOKEN,
            led_profile=led_profile,
            source_pixels=source_pixels,
        )
    )
    frame = numbered(1024, len(led_profile))
    sender.send(frame)
    expected = frame[list(source_pixels)][:, ON_THE_WIRE[led_profile]].tobytes()
    assert b"".join(packet[12:] for packet in packets(sender)) == expected


@pytest.mark.parametrize(
    "dtype", [np.uint8, np.int64, np.float16, np.float32, np.float64, np.longdouble]
)
def test_levels_clamp_then_truncate(dtype: type[np.number]) -> None:
    sender = strip(3, 1)
    sender.send(np.array([[0, 254.9, 255]]).astype(dtype))
    assert packets(sender)[0][12:] == bytes([0, 254, 255])
    if np.dtype(dtype).kind != "u":
        sender.send(np.array([[-7, 300, 12]]).astype(dtype))
        assert packets(sender)[1][12:] == bytes([0, 255, 12])


def test_a_strided_frame_is_sent_as_it_reads() -> None:
    sender = strip(3, 4)
    frame = numbered(8, 3)[::-2]
    sender.send(frame)
    assert packets(sender)[0][12:] == frame.tobytes()


def test_an_invalid_frame_sends_nothing() -> None:
    sender = strip(3, 2)
    for frame in (
        np.array([[1, 2, 3], [4, 5, np.nan]]),
        np.array([[1, 2, 3], [4, np.nan, 6]], np.float32),
        np.zeros((1, 3)),
        np.zeros((3, 3)),
        np.zeros((2, 4)),
        np.zeros(6),
        bytes(5),
        bytes(3),
    ):
        with pytest.raises(ValueError):
            sender.send(frame)
    assert packets(sender) == []


def test_a_new_token_counts_from_the_next_frame() -> None:
    sender = strip(3, 301)
    sender.send(bytes(903))
    sender.set_token(OTHER_TOKEN)
    sender.send(bytes(903))
    assert [packet[1:9] for packet in packets(sender)] == [
        TOKEN,
        TOKEN,
        OTHER_TOKEN,
        OTHER_TOKEN,
    ]


@pytest.mark.parametrize(
    "token", [b"", b"short", bytes(9), "a1a2a3a4", bytearray(8), None]
)
def test_a_wrong_token_is_refused_and_the_old_one_stays(token: object) -> None:
    sender = strip(1, 1)
    with pytest.raises((TypeError, ValueError)):
        sender.set_token(token)  # type: ignore[arg-type]
    sender.send(bytes(3))
    assert packets(sender)[0][1:9] == TOKEN


def test_the_token_stands_in_no_repr_and_no_error() -> None:
    secret = b"SeCrEt!"
    sender = strip(3, 1)
    with pytest.raises(ValueError) as refused:
        sender.set_token(secret)
    with pytest.raises(ValueError) as refused_natively:
        sender._engine.set_token(secret)
    sender.set_token(secret + b"!")
    texts = [
        repr(sender),
        repr(vars(sender)),
        repr(sender._engine),
        str(refused.value),
        str(refused_natively.value),
    ]
    for text in texts:
        assert "SeCrEt" not in text
        assert str(list(secret))[1:-1] not in text


@pytest.mark.parametrize(
    ("changes", "error"),
    [
        ({"version": 0}, ValueError),
        ({"version": 4}, ValueError),
        ({"version": True}, TypeError),
        ({"token": bytes(7)}, ValueError),
        ({"port": 0}, ValueError),
        ({"pixel_count": 0}, ValueError),
        ({"source_pixels": ()}, ValueError),
        ({"source_pixels": (0, 2)}, ValueError),
        ({"source_pixels": (-1,)}, ValueError),
        ({"source_pixels": [0, 1]}, TypeError),
        ({"source_pixels": (0.0,)}, TypeError),
        # The lights of these kinds have no red, green and blue, or in an unknown order.
        ({"led_profile": "AWW"}, ValueError),
        ({"led_profile": "RBW"}, ValueError),
        ({"led_profile": (0, 1, 2)}, ValueError),
        ({"version": 1, "source_pixels": (0,) * 256}, ValueError),
        ({"version": 2, "source_pixels": (0,) * 21833}, ValueError),
        ({"version": 3, "source_pixels": (0,) * 76801}, ValueError),
    ],
)
def test_a_layout_the_light_cannot_take_is_refused(
    changes: dict[str, object], error: type[Exception]
) -> None:
    settings = {"pixel_count": 2, "token": TOKEN} | changes
    with pytest.raises(error):
        captured(lambda: TwinklySender("127.0.0.1", **settings))  # type: ignore[arg-type]


@pytest.mark.parametrize("destination", ["127.0.0.1", IPv4Address("127.0.0.1")])
def test_loopback_delivery_token_change_and_close(
    destination: str | IPv4Address,
) -> None:
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as light:
        light.bind(("127.0.0.1", 0))
        light.settimeout(1)
        port = light.getsockname()[1]
        sender = TwinklySender(destination, 301, token=TOKEN, port=port)
        frame = numbered(301, 3)
        senders = set()
        for token in (TOKEN, OTHER_TOKEN):
            sender.set_token(token)
            sender.send(frame)
            received = [light.recvfrom(2048) for _ in range(2)]
            assert b"".join(packet[12:] for packet, _ in received) == frame.tobytes()
            assert {packet[1:9] for packet, _ in received} == {token}
            senders |= {address for _, address in received}
        # The new token went out over the same socket.
        assert len(senders) == 1
        sender.close()
        sender.close()
        assert sender.closed
        with pytest.raises(RuntimeError):
            sender.send(frame)
        with pytest.raises(RuntimeError):
            sender.set_token(TOKEN)


def test_a_new_token_waits_without_the_gil() -> None:
    sender = strip(3, 1)
    assert_waits_without_the_gil(
        sender._engine._test_hold_lock, lambda: sender.set_token(OTHER_TOKEN)
    )
    sender.close()


def test_service_and_the_dark_picture_have_every_fragment_and_the_new_token() -> None:
    now = 0.0
    wire = Wire(mode="capture", clock=lambda: now)
    sender = captured(lambda: TwinklySender("127.0.0.1", 301, token=TOKEN), wire)
    frame = numbered(301, 3)
    sender.send(frame)
    sender.set_token(OTHER_TOKEN)
    now = 1.0
    sender.service()
    sender.close(blackout=True)
    sent = packets(sender)
    assert [packet[1:9] for packet in sent] == [TOKEN] * 2 + [OTHER_TOKEN] * 4
    levels = [b"".join(p[12:] for p in sent[i : i + 2]) for i in (0, 2, 4)]
    assert levels == [frame.tobytes(), frame.tobytes(), bytes(903)]
