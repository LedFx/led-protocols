"""What HyperHDR shows of "RGB (HyperHDR)" packets."""

import pytest
from colors import CLOCK, DTYPES, ORDERS, captured, expected, frame_of, send_at, sent
from reference.hyperhdr.simulator import HyperHdr

from led_protocols import UDPRealtimeSender
from led_protocols._sender import ColorOrder


def sender_of(
    pixels: int, order: ColorOrder = "RGB", timeout: int = 1
) -> UDPRealtimeSender:
    return captured(
        lambda: UDPRealtimeSender(
            "127.0.0.1",
            pixels,
            packet_type="RGB (HyperHDR)",
            timeout=timeout,
            color_order=order,
        )
    )


def show(light: HyperHdr, packets: list[bytes]) -> bytes:
    for packet in packets:
        light.receive(packet)
    return b"".join(bytes(led) for led in light.leds)


@pytest.mark.parametrize("dtype", DTYPES)
@pytest.mark.parametrize("pixels", [1, 2, 487, 500])
def test_it_shows_every_led(pixels: int, dtype: str) -> None:
    frame = frame_of(pixels, dtype)
    for order in ORDERS:
        light, sender = HyperHdr(), sender_of(pixels, order)
        sender.send(frame)
        assert show(light, sent(sender)) == expected(frame, order, "None")


@pytest.mark.parametrize("timeout", [1, 5, 10, 255])
def test_a_still_picture_stays(timeout: int) -> None:
    light, sender = HyperHdr(), sender_of(5, timeout=timeout)
    frame, handed_over = frame_of(5, "uint8"), 0
    for tenth in range(100):
        send_at(sender, frame, tenth / 10)
        packets = sent(sender)[handed_over:]
        handed_over += len(packets)
        assert show(light, packets) == expected(frame, "RGB", "None")
        light.wait(0.1)


def test_service_keeps_a_still_picture() -> None:
    light, sender = HyperHdr(), sender_of(5, timeout=60)
    frame, handed_over = frame_of(5, "uint8"), 0
    send_at(sender, frame, 0)
    for tenth in range(100):
        CLOCK.now = tenth / 10
        sender.service()
        packets = sent(sender)[handed_over:]
        handed_over += len(packets)
        assert show(light, packets) == expected(frame, "RGB", "None")
        light.wait(0.1)
    # Every 0.7 seconds, as a call comes ten times a second.
    assert handed_over == 15


@pytest.mark.parametrize("size", [0, 1, 4, 1501, 1503])
def test_it_refuses_other_lengths(size: int) -> None:
    light = HyperHdr()
    light.receive(b"\1\2\3")
    assert show(light, [bytes(size)]) == b"\1\2\3"
    assert light.refused == [f"{size} bytes"]
