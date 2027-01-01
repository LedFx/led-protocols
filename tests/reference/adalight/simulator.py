"""An Arduino with Adafruit's LEDstream sketch and a strip of WS2801 LEDs.

A port of Arduino/LEDstream/LEDstream.pde, in original/. Copyright Adafruit Industries,
LGPL-3.0 or later.
"""

MAGIC = b"Ada"


class LedStream:
    def __init__(self, leds: int) -> None:
        self.refused: list[str] = []
        # Every frame that was complete, since a picture can hide the one before it.
        self.frames: list[bytes] = []
        self._levels = bytes(leds * 3)
        self._buffer = bytearray()
        self._frame = bytearray()
        self._remaining = 0
        self._idle = 0.0

    @property
    def leds(self) -> list[tuple[int, ...]]:
        """In the order of the bytes, since the sketch hands them on as they come."""
        levels = self._levels
        return [tuple(levels[i : i + 3]) for i in range(0, len(levels), 3)]

    def receive(self, data: bytes) -> None:
        """The state machine in setup(): MODE_HEADER, then MODE_DATA"""
        self._idle = 0.0
        self._buffer += data
        while self._buffer:
            if self._remaining:
                taken = self._buffer[: self._remaining]
                del self._buffer[: self._remaining]
                self._frame += taken
                self._remaining -= len(taken)
                if not self._remaining:
                    self._latch()
            elif len(self._buffer) < 6:
                break
            else:
                self._seek_header()

    def _seek_header(self) -> None:
        """What doesn't match is gone, with the byte that should have matched.

        The loop of the sketch counts a wrong third letter as a match, so only the
        checksum can refuse that header.
        """
        for at, letter in enumerate(MAGIC[:2]):
            if self._buffer[at] != letter:
                self.refused.append(f"{bytes(self._buffer[: at + 1])!r}")
                del self._buffer[: at + 1]
                return
        high, low, checksum = self._buffer[3:6]
        if checksum == high ^ low ^ 0x55:
            self._remaining = 3 * (256 * high + low + 1)
            del self._buffer[:6]
        else:
            # The search goes on behind the magic word.
            self.refused.append("checksum")
            del self._buffer[:3]

    def _latch(self) -> None:
        """Each LED keeps the first color it gets, and hands on the others."""
        frame, size = bytes(self._frame), len(self._levels)
        self.frames.append(frame)
        self._levels = (frame + self._levels[len(frame) :])[:size]
        self._frame.clear()

    def wait(self, seconds: float) -> None:
        """After fifteen seconds without data all LEDs go dark."""
        self._idle += seconds
        if self._idle > 15:
            self._levels = bytes(len(self._levels))
