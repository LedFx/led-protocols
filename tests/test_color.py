"""The color order and the white LEDs, which Art-Net, DDP and UDP realtime share."""

from collections.abc import Callable
from itertools import product
from typing import get_args

import numpy as np
import pytest
from colors import (
    DTYPES,
    ORDERS,
    WHITE_MODES,
    WHITES,
    captured,
    expected,
    frame_of,
    send_at,
    sent,
)

from led_protocols import ArtNetSender, DDPSender, UDPRealtimeSender
from led_protocols._sender import ColorOrder, Wire, _on_wire
from led_protocols.udp_realtime import PacketType


def ddp(pixels: int, order: ColorOrder, white: str) -> DDPSender:
    return captured(
        lambda: DDPSender(
            "127.0.0.1", pixels, color_order=order, white_mode=WHITE_MODES[white]
        )
    )


def realtime(
    pixels: int, packet_type: PacketType, order: ColorOrder, white: str
) -> UDPRealtimeSender:
    return captured(
        lambda: UDPRealtimeSender(
            "127.0.0.1",
            pixels,
            packet_type=packet_type,
            color_order=order,
            white_mode=WHITE_MODES[white],
        )
    )


@pytest.mark.parametrize("dtype", DTYPES)
@pytest.mark.parametrize("pixels", [1, 5, 360, 361, 480, 481, 1000])
def test_ddp_sends_the_colors_in_order_and_says_when_they_have_white(
    pixels: int, dtype: str
) -> None:
    frame = frame_of(pixels, dtype)
    for order, white in product(ORDERS, WHITES):
        sender = ddp(pixels, order, white)
        sender.send(frame)
        packets = sent(sender)
        assert b"".join(p[10:] for p in packets) == expected(frame, order, white)
        # 3waylabs.com/ddp: 0 0 TTT SSS, with TTT 1 for RGB and 3 for RGBW, and SSS 3
        # for eight bits. WLED calls them DDP_TYPE_RGB24 and DDP_TYPE_RGBW32.
        assert {p[2] for p in packets} == {0x0B if white == "None" else 0x1B}
        offsets = [int.from_bytes(p[4:8], "big") for p in packets]
        assert offsets == [i * 1440 for i in range(len(packets))]
        assert all(int.from_bytes(p[8:10], "big") == len(p) - 10 for p in packets)
        assert [p[0] for p in packets] == [0x40] * (len(packets) - 1) + [0x41]


def test_every_ddp_packet_has_whole_leds() -> None:
    for white, channels in (("None", 3), ("Zero", 4)):
        sender = ddp(1000, "RGB", white)
        sender.send(bytes(3000))
        assert all((len(p) - 10) % channels == 0 for p in sent(sender))


def test_ddp_clamps_before_it_takes_out_the_white() -> None:
    sender = ddp(2, "GRB", "Accurate")
    sender.send(np.array([[256.5, 300.0, 10.9], [-1.0, 5.0, 4.0]]))
    # 255, 255, 10 and 0, 5, 4
    assert sent(sender)[0][10:] == bytes([245, 245, 0, 10, 5, 0, 4, 0])


@pytest.mark.parametrize("dtype", DTYPES)
@pytest.mark.parametrize("pixels", [1, 5, 364])
def test_drgbw_sends_white(pixels: int, dtype: str) -> None:
    frame = frame_of(pixels, dtype)
    for order, white in product(ORDERS, WHITES):
        sender = realtime(pixels, "DRGBW", order, white)
        sender.send(frame)
        # DRGBW always has a fourth channel: without white LEDs it is 0, as ever.
        channels = expected(frame, order, "Zero" if white == "None" else white)
        assert sent(sender) == [bytes([3, 2]) + channels]


@pytest.mark.parametrize("white", WHITES)
@pytest.mark.parametrize(
    "packet_type,pixels,header,first",
    [
        ("DRGB", 300, 2, b"\x02\x02"),
        ("DNRGB", 300, 4, b"\x04\x02\x00\x00"),
        ("RGB (HyperHDR)", 300, 0, b""),
        ("adaptive_smallest", 200, 2, b"\x02\x02"),
        ("DRGBW", 365, 2, b"\x02\x02"),
    ],
)
def test_a_packet_without_white_has_the_whole_color(
    packet_type: PacketType, pixels: int, header: int, first: bytes, white: str
) -> None:
    frame = frame_of(pixels, "uint8")
    sender = realtime(pixels, packet_type, "BRG", white)
    sender.send(frame)
    [packet] = sent(sender)
    assert packet[:header] == first
    assert packet[header:] == expected(frame, "BRG", "None")


def test_warls_sends_the_changed_leds_in_order() -> None:
    sender = realtime(4, "WARLS", "GRB", "Accurate")
    frame = np.zeros((4, 3), dtype=np.uint8)
    send_at(sender, frame, 0.0)
    frame[2] = (10, 20, 30)
    send_at(sender, frame, 0.1)
    assert sent(sender)[1] == bytes([1, 2, 2, 20, 10, 30])


def test_the_same_frame_is_still_left_out() -> None:
    sender = realtime(4, "DRGBW", "GRB", "Brighter")
    frame = frame_of(4, "float64")
    send_at(sender, frame, 0.0)
    send_at(sender, frame.copy(), 0.1)
    assert len(sent(sender)) == 1
    send_at(sender, frame, 1.5)
    assert sent(sender)[0] == sent(sender)[1]


def test_ddp_and_drgbw_light_an_led_as_art_net_does() -> None:
    frame = frame_of(100, "uint8")
    for order, white in product(ORDERS, WHITES[1:]):
        art_net = ArtNetSender._test_sender(
            destination="127.0.0.1",
            port=6454,
            universe=0,
            packet_size=512,
            even_packet_size=True,
            dmx_start_address=1,
            pixel_count=100,
            pixels_per_device=0,
            pre_amble=b"",
            post_amble=b"",
            rgb_order=order,
            white_mode=white,
            broadcast=False,
            mode="capture",
        )
        art_net.send(frame)
        by_ddp, by_drgbw = (
            ddp(100, order, white),
            realtime(100, "DRGBW", order, white),
        )
        by_ddp.send(frame)
        by_drgbw.send(frame)
        channels = sent(art_net)[0][18 : 18 + 400]
        assert sent(by_ddp)[0][10:] == channels
        assert sent(by_drgbw)[0][2:] == channels


def test_ddp_names_what_it_takes() -> None:
    make: Callable[..., DDPSender] = DDPSender
    with pytest.raises(ValueError, match="color_order must be one of 'RGB', .*'RGBW'"):
        make("127.0.0.1", 1, color_order="RGBW")
    with pytest.raises(ValueError, match="white_mode must be one of 'zero', .*'None'"):
        make("127.0.0.1", 1, white_mode="None")


@pytest.mark.parametrize("dtype", DTYPES)
@pytest.mark.parametrize("pixels", [1, 5, 360, 361, 1000])
def test_ddp_sends_the_white_that_a_frame_has(pixels: int, dtype: str) -> None:
    levels = np.arange(pixels * 4).reshape(pixels, 4) * 71 % 256
    frame = (levels if dtype in ("uint8", "int16") else levels + 0.75).astype(dtype)
    for order in ORDERS:
        with _on_wire(Wire(mode="capture")):
            sender = DDPSender(
                "127.0.0.1", pixels, color_order=order, white_mode="given"
            )
        sender.send(frame)
        columns = [*map("RGB".index, order), 3]
        packets = sent(sender)
        assert (
            b"".join(p[10:] for p in packets)
            == levels[:, columns].astype(np.uint8).tobytes()
        )
        assert {p[2] for p in packets} == {0x1B}
        with pytest.raises(
            ValueError, match=rf"^{pixels} LEDs? needs? {pixels * 4} values"
        ):
            sender.send(bytes(pixels * 3))


@pytest.mark.parametrize("dtype", DTYPES)
def test_drgbw_sends_the_white_that_a_frame_has(dtype: str) -> None:
    levels = np.arange(364 * 4).reshape(364, 4) * 71 % 256
    frame = (levels if dtype in ("uint8", "int16") else levels + 0.75).astype(dtype)
    sender = captured(
        lambda: UDPRealtimeSender(
            "127.0.0.1", 364, packet_type="DRGBW", white_mode="given"
        )
    )
    assert send_at(sender, frame, 0)
    assert sent(sender) == [bytes([3, 2]) + levels.astype(np.uint8).tobytes()]
    assert not send_at(sender, frame.copy(), 0.1)
    # The very last level is the white of the last LED.
    frame[-1, -1] = 9
    assert send_at(sender, frame, 0.2)
    assert sent(sender)[1][-1] == 9
    with pytest.raises(ValueError, match="364 LEDs need 1456 values, not 1092"):
        sender.send(bytes(364 * 3))


def test_only_drgbw_takes_white_from_a_frame() -> None:
    kinds: tuple[PacketType, ...] = get_args(PacketType)
    for packet_type in kinds:
        pixels = 365 if packet_type == "DRGBW" else 1
        with pytest.raises(ValueError, match='"given" needs DRGBW'):
            UDPRealtimeSender(
                "127.0.0.1", pixels, packet_type=packet_type, white_mode="given"
            )
