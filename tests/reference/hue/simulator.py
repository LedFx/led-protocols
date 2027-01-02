"""The lights of a Hue entertainment area, behind diyHue's bridge.

A port of frame_length_ok(), FrameReader.feed() and parse_v2() in
BridgeEmulator/services/entertainment_stream.py, and of the loop in entertainment.py that
gives the colors to the lights. Copyright the diyHue project, Apache License 2.0.

One rule is the maker's: a message has at most 20 channels. diyHue takes 255.
https://developers.meethue.com/hue-entertainment/hue-entertainment-api/ (needs an account)
"""

from collections.abc import Sequence

MAGIC = b"HueStream"
HEADER = 52
CHANNEL = 7
MAX_FRAME = HEADER + 255 * CHANNEL
RGB = 0
MOST_CHANNELS = 20


class HueArea:
    """It gets what comes out of DTLS."""

    def __init__(self, channels: Sequence[int]) -> None:
        self.refused: list[str] = []
        # The three numbers of each channel, of 16 bits.
        self.channels: dict[int, tuple[int, ...]] = {
            name: (0, 0, 0) for name in channels
        }
        # Every whole message: its sequence number, its area, and its channels.
        self.messages: list[tuple[int, bytes, list[tuple[int, ...]]]] = []
        self._buffer = bytearray()

    @property
    def leds(self) -> list[tuple[int, ...]]:
        """diyHue takes the high byte of each number."""
        return [tuple(part >> 8 for part in color) for color in self.channels.values()]

    def receive(self, data: bytes) -> None:
        """FrameReader.feed(): a message ends where the next one starts, or where its
        length is right."""
        self._buffer += data
        start = self._buffer.find(MAGIC)
        if start < 0:
            # The magic word can be cut in two.
            del self._buffer[: -len(MAGIC) + 1]
            return
        del self._buffer[:start]
        while self._buffer:
            end = self._buffer.find(MAGIC, len(MAGIC))
            if end >= 0:
                message = bytes(self._buffer[:end])
                del self._buffer[:end]
                if self._length_fits(message):
                    self._show(message)
                else:
                    self.refused.append("length")
                continue
            if self._length_fits(self._buffer):
                message = bytes(self._buffer)
                self._buffer.clear()
                self._show(message)
            elif len(self._buffer) > MAX_FRAME:
                self._buffer.clear()
                self.refused.append("length")
            break

    def _length_fits(self, message: bytes | bytearray) -> bool:
        """frame_length_ok(). Version 1 is refused here, since nothing sends it."""
        size = len(message)
        return size >= HEADER and message[9] == 2 and (size - HEADER) % CHANNEL == 0

    def _show(self, message: bytes) -> None:
        """parse_v2(), then the loop over the entries"""
        found = [
            (
                message[at],
                message[at + 1] << 8 | message[at + 2],
                message[at + 3] << 8 | message[at + 4],
                message[at + 5] << 8 | message[at + 6],
            )
            for at in range(HEADER, len(message), CHANNEL)
        ]
        self.messages.append((message[11], message[16:HEADER], list(found)))
        if message[14] != RGB:
            self.refused.append("color space")
            return
        if len(found) > MOST_CHANNELS:
            self.refused.append("more than 20 channels")
            return
        for channel, *color in found:
            if channel in self.channels:
                self.channels[channel] = tuple(color)
            else:
                self.refused.append(f"channel {channel}")
