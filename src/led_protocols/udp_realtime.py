"""WLED realtime sender with original-value traffic suppression."""

from ipaddress import IPv4Address, IPv6Address
from typing import Self

from led_protocols._destination import SocketDestination
from led_protocols._sender import _StatefulSender

# HyperHDR gives the LEDs back after this many seconds without a packet, whatever the
# timeout, which its packets have no room for.
_HYPERHDR_WAITS = 3


class UDPRealtimeSender(_StatefulSender):
    """WLED realtime with exact original deltas and whole-frame refresh.

    now uses a monotonic clock. Floating encoding follows the deterministic DDP
    wrap policy, independently of original-value comparisons. No input aliases
    survive send; callers must not mutate input during send.

    keepalive_interval: seconds after which an unchanged frame is sent again. None, the
    default, is half the timeout, and 1.5 at most for RGB (HyperHDR). In WARLS and
    adaptive_smallest a frame has only its changed LEDs, but once per interval it has
    every LED, so that a light that lost a packet or restarted catches up, also while
    the picture changes.

    minimise_traffic: leave out an unchanged frame until then. Otherwise every frame is
    sent. In WARLS and adaptive_smallest an unchanged one without every LED then has
    none, and only keeps the light in realtime mode.

    rgb_order and white_mode are those of ArtNetSender. Only DRGBW packets have room
    for white, for 364 LEDs at most. Any other packets, also those that DRGBW falls
    back to for more LEDs, carry the whole color in red, green and blue.

    RGB (HyperHDR) takes at most 500 LEDs and raises ValueError for more, as HyperHDR
    drops every longer packet.
    """

    _protocol = "realtime"

    def __init__(
        self,
        *,
        destination: str | IPv4Address | IPv6Address,
        pixel_count: int,
        packet_type: str,
        timeout: int,
        minimise_traffic: bool,
        port: int = 21324,
        keepalive_interval: float | None = None,
        rgb_order: str = "RGB",
        white_mode: str = "None",
    ) -> None:
        self._setup(
            destination=destination,
            pixel_count=pixel_count,
            packet_type=packet_type,
            timeout=timeout,
            minimise_traffic=minimise_traffic,
            port=port,
            keepalive_interval=keepalive_interval,
            rgb_order=rgb_order,
            white_mode=white_mode,
        )

    def _setup(
        self,
        *,
        destination: str | IPv4Address | IPv6Address,
        pixel_count: int,
        packet_type: str,
        timeout: int,
        minimise_traffic: bool,
        port: int = 21324,
        keepalive_interval: float | None = None,
        rgb_order: str = "RGB",
        white_mode: str = "None",
        mode: str = "socket",
        backend: str = "batched",
        batch_size: int = 64,
        override_destination: SocketDestination | None = None,
    ) -> None:
        if keepalive_interval is None:
            hyperhdr = packet_type == "RGB (HyperHDR)"
            keepalive_interval = (
                min(timeout, _HYPERHDR_WAITS) if hyperhdr else timeout
            ) / 2
        self._initialize_stateful(
            destination=destination,
            port=port,
            pixel_count=pixel_count,
            mode_name=packet_type,
            paths=[],
            timeout=timeout,
            minimise=minimise_traffic,
            interval=keepalive_interval,
            mode=mode,
            backend=backend,
            batch_size=batch_size,
            override_destination=override_destination,
            rgb_order=rgb_order,
            white_mode=white_mode,
        )

    @classmethod
    def _test_sender(
        cls,
        *,
        destination: str | IPv4Address | IPv6Address,
        pixel_count: int,
        packet_type: str,
        timeout: int,
        minimise_traffic: bool,
        port: int = 21324,
        keepalive_interval: float | None = None,
        rgb_order: str = "RGB",
        white_mode: str = "None",
        mode: str,
        backend: str = "batched",
        batch_size: int = 64,
        override_destination: SocketDestination | None = None,
    ) -> Self:
        sender = cls.__new__(cls)
        sender._setup(
            destination=destination,
            pixel_count=pixel_count,
            packet_type=packet_type,
            timeout=timeout,
            minimise_traffic=minimise_traffic,
            port=port,
            keepalive_interval=keepalive_interval,
            rgb_order=rgb_order,
            white_mode=white_mode,
            mode=mode,
            backend=backend,
            batch_size=batch_size,
            override_destination=override_destination,
        )
        return sender
