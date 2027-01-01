"""HyperHDR's raw UDP server, the receiver of "RGB (HyperHDR)" packets.

A port of sources/base/RawUdpServer.cpp. Copyright (c) 2020-2026 awawa-dev, MIT license.
"""


class HyperHdr:
    def __init__(self) -> None:
        self.refused: list[str] = []
        self._leds: list[tuple[int, ...]] = []
        self._idle = 0.0

    @property
    def leds(self) -> list[tuple[int, ...]]:
        """As many as the last datagram had. None once the input is inactive."""
        return list(self._leds)

    def receive(self, data: bytes) -> None:
        """readPendingDatagrams()"""
        if len(data) % 3 or len(data) > 1500 or not data:
            self.refused.append(f"{len(data)} bytes")
            return
        self._leds = [tuple(data[i : i + 3]) for i in range(0, len(data), 3)]
        self._idle = 0.0

    def wait(self, seconds: float) -> None:
        """dataTimeout(), three seconds after the last datagram"""
        self._idle += seconds
        if self._idle >= 3:
            self._leds = []
