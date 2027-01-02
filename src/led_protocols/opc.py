"""Open Pixel Control sender with an owned native UDP transport."""

from led_protocols._sender import Host, _PacketSender
from led_protocols._validation import _integer


class OPCSender(_PacketSender):
    """Open Pixel Control over UDP, which most servers don't take: one datagram a frame."""

    _protocol = "opc"

    def __init__(
        self,
        host: Host,
        pixel_count: int,
        *,
        port: int = 7890,
        channel: int = 0,
    ) -> None:
        _integer(channel, "channel", 0, 255)
        # What fits in a datagram.
        self._open(host, pixel_count, 21834, port, channel)
