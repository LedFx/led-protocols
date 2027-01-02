"""DDP sender with an owned native UDP transport."""

from led_protocols._sender import ColorOrder, Host, WhiteMode, _PacketSender
from led_protocols._validation import _integer


class DDPSender(_PacketSender):
    """DDP in 1440-byte chunks, with a final PUSH and sequences 1..15.

    color_order is the order of the light's color channels. With a white_mode four
    channels go out for each LED, and the packets say that they are RGBW: with "zero"
    the white LEDs stay dark, with "brighter" they shine with what red, green and blue
    have in common, with "accurate" that is taken out of the colors, and with "given" a
    frame has four values for each LED, and the fourth is the white.

    WLED lets go 2.5 seconds after the last packet.
    """

    _protocol = "ddp"
    service_interval: float | None = 0.8

    def __init__(
        self,
        host: Host,
        pixel_count: int,
        *,
        port: int = 4048,
        destination_id: int = 1,
        color_order: ColorOrder = "RGB",
        white_mode: WhiteMode | None = None,
    ) -> None:
        _integer(destination_id, "destination_id", 1, 255)
        # The offset of a packet has 32 bits.
        most = (2**32 - 1) // (3 if white_mode is None else 4)
        self._open(
            host, pixel_count, most, port, destination_id, color_order, white_mode
        )
