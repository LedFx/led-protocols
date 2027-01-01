"""A Twinkly light in its real-time mode.

After "Real time LED UDP datagram format" and "Frame format" in docs/protocol_details.rst
of xled-docs. Copyright Pavol Babinčák and others, MIT License.
"""

FRAGMENT = 900


class TwinklyLight:
    def __init__(self, leds: int, channels: int, version: int, token: bytes) -> None:
        self.refused: list[str] = []
        self.version = version
        self.token = token
        self._channels = channels
        self._levels = bytearray(leds * channels)

    @property
    def leds(self) -> list[tuple[int, ...]]:
        """Red, green, blue and, last, white. An RGBW light has white first."""
        size, levels = self._channels, self._levels
        made = [tuple(levels[i : i + size]) for i in range(0, len(levels), size)]
        return made if size == 3 else [(*led[1:], led[0]) for led in made]

    def receive(self, data: bytes) -> None:
        """Each datagram shows at once, a part of a frame too."""
        header = 12 if self.version == 3 else 10
        if len(data) < header:
            return self.refused.append("no header")
        if data[0] != self.version:
            return self.refused.append(f"version {data[0]}")
        if data[1:9] != self.token:
            return self.refused.append("token")
        levels, start = data[header:], 0
        if self.version == 3:
            if data[9:11] != b"\0\0":
                return self.refused.append("header")
            start = data[11] * FRAGMENT
            size = min(FRAGMENT, len(self._levels) - start)
        else:
            size = len(self._levels)
            count = size // self._channels if self.version == 1 else 0
            if data[9] != count:
                return self.refused.append("header")
        if size <= 0 or len(levels) != size:
            return self.refused.append("length")
        self._levels[start : start + size] = levels
        return None
