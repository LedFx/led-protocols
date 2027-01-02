"""WLED's realtime UDP packets, and HyperHDR's raw RGB."""

from typing import Literal

from led_protocols._sender import (
    ColorOrder,
    Host,
    WhiteMode,
    _light_colors,
    _StatefulSender,
)
from led_protocols._validation import _choice, _integer

PacketType = Literal[
    "DRGB", "WARLS", "DRGBW", "DNRGB", "adaptive_smallest", "RGB (HyperHDR)"
]

# The packets for HyperHDR have no room for a timeout. After so many seconds without one WLED,
# which takes them too, goes back to its own effect. HyperHDR does after 3.
_HYPERHDR_WAITS = 2.5
# So often a frame goes out in the timeout: then one may get lost, also if service() comes a
# little late and the picture stood still just after the last call.
_IN_A_TIMEOUT = 3


class UDPRealtimeSender(_StatefulSender):
    """WLED's realtime UDP packets, or raw RGB as HyperHDR takes it.

    packet_type: "DNRGB" has room for every number of LEDs. The others have a limit, and
    above it the sender uses DRGB or DNRGB. Only "RGB (HyperHDR)" raises ValueError for
    more than its 500 LEDs, as HyperHDR drops every longer packet.

    timeout: seconds without a packet after which WLED goes back to its own effect.

    skip_unchanged: leave out a frame that is equal to the last one, until
    keepalive_interval is over. Without it every frame is sent. In WARLS and
    adaptive_smallest an unchanged one then has no LEDs, and only keeps the light in
    realtime mode.

    keepalive_interval: seconds after which an unchanged frame is sent again. None, the
    default, is a third of the timeout, so that one packet may get lost. For "RGB
    (HyperHDR)" it is a third of 2.5 seconds at most. In WARLS and adaptive_smallest a frame has only its changed LEDs, but once per interval it has
    every LED, so that a light that lost a packet or restarted catches up, also while
    the picture changes.

    color_order and white_mode are those of DDPSender. Only DRGBW packets have room for
    white, for 364 LEDs at most. Any other packets, also those that DRGBW falls back to
    for more LEDs, carry the whole color in red, green and blue, and "given" raises
    ValueError for them.
    """

    _protocol = "realtime"

    def __init__(
        self,
        host: Host,
        pixel_count: int,
        *,
        port: int = 21324,
        packet_type: PacketType = "DNRGB",
        timeout: int = 2,
        skip_unchanged: bool = True,
        keepalive_interval: float | None = None,
        color_order: ColorOrder = "RGB",
        white_mode: WhiteMode | None = None,
    ) -> None:
        _integer(pixel_count, "pixel_count", 1, 65536)
        _choice(packet_type, "packet_type", PacketType)
        _integer(timeout, "timeout", 1, 255)
        _light_colors(color_order, white_mode)
        if keepalive_interval is None:
            hyperhdr = packet_type == "RGB (HyperHDR)"
            keepalive_interval = (
                min(timeout, _HYPERHDR_WAITS) if hyperhdr else timeout
            ) / _IN_A_TIMEOUT
        self._open(
            host,
            pixel_count,
            port,
            packet_type,
            keepalive_interval,
            timeout=timeout,
            skip_unchanged=skip_unchanged,
            color_order=color_order,
            white_mode=white_mode,
        )
