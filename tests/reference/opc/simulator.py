"""A strand of pixels behind Open Pixel Control's own server.

A port of opc_receive() in src/opc_server.c, in original/. Copyright 2013 Ka-Ping Yee,
Apache License 2.0. What a strand does with a message is from the specification.
"""

SET_PIXELS = 0


class OpcStrand:
    """The server reads a stream: a message may come in pieces, or several at once."""

    def __init__(self, leds: int, channel: int = 1) -> None:
        self.refused: list[str] = []
        # Every message that sets pixels: its channel, and the pixels.
        self.messages: list[tuple[int, bytes]] = []
        self._channel = channel
        self._levels = bytes(leds * 3)
        self._buffer = bytearray()

    @property
    def leds(self) -> list[tuple[int, ...]]:
        levels = self._levels
        return [tuple(levels[i : i + 3]) for i in range(0, len(levels), 3)]

    def receive(self, data: bytes) -> None:
        self._buffer += data
        while len(self._buffer) >= 4:
            channel, command, high, low = self._buffer[:4]
            size = 4 + (high << 8 | low)
            if len(self._buffer) < size:
                break
            payload = bytes(self._buffer[4:size])
            del self._buffer[:size]
            if command == SET_PIXELS:
                self._set_pixels(channel, payload[: len(payload) // 3 * 3])
            else:
                self.refused.append(f"command {command}")

    def _set_pixels(self, channel: int, pixels: bytes) -> None:
        """Channel 0 is for all strands. Pixels that get no color keep theirs."""
        self.messages.append((channel, pixels))
        if channel not in (0, self._channel):
            self.refused.append(f"channel {channel}")
            return
        size = len(self._levels)
        self._levels = (pixels + self._levels[len(pixels) :])[:size]
