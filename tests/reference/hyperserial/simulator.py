"""A board with a HyperSerial firmware and its LED strip, as SOURCE.md says."""

from collections.abc import Callable
from typing import Literal

Board = Literal["ESP32", "ESP8266", "Pico"]
Strip = Literal["SK6812 cold", "SK6812 neutral", "WS281x", "APA102", "WS2801"]

HELLO = "Awa driver 11."
MOST_LEDS = 4096


def sent_order(board: Board, strip: Strip) -> str:
    """The order in which the firmware sends a LED's channels down the strip.

    ``main.cpp`` of each board picks the driver; L is the brightness of an APA102.
    """
    if strip == "WS281x":
        return "GRB"
    if strip == "APA102":
        return "LBGR"
    if strip == "WS2801":
        return "RGB" if board == "Pico" else "RBG"
    return "GRBW"


class HyperSerial:
    """Follows ``processData`` in the firmware's ``main.h``, one method for each state.

    ``chip_order`` is the order in which the LEDs of the strip take red, green and blue.
    Without it they take the one that the firmware sends.
    """

    def __init__(
        self,
        board: Board = "ESP32",
        strip: Strip = "WS281x",
        chip_order: str | None = None,
    ) -> None:
        self._board = board
        self._strip = strip
        self._order = sent_order(board, strip)
        colors = iter(chip_order or self._order.strip("LW"))
        self._chip_order = "".join(
            channel if channel in "LW" else next(colors) for channel in self._order
        )
        # setup() in main.cpp. The Pico has none, so each of its strips is a cold one.
        self.calibration = (
            (0xFF, 0xB0, 0xB0, 0x70)
            if strip == "SK6812 neutral" and board != "Pico"
            else (0xFF, 0xA0, 0xA0, 0xA0)
        )
        self._tables = [_table(factor) for factor in self.calibration]
        self._pixels: list[bytes] | None = None
        self._state: Callable[[int], None] = self._header_a
        self._version = 1
        self._count = 0
        self._header_check = 0
        self._index = 0
        self._color: list[int] = []
        self._incoming_calibration: list[int] = []
        self._fletcher1 = 0
        self._fletcher2 = 0
        self._fletcher_ext = 0
        self._position = 0
        self.wire = b""
        self.frames = 0
        self.said: list[str] = []
        self._refused: list[str] = []

    @property
    def leds(self) -> list[tuple[int, ...]]:
        """Red, green and blue of each LED, then its white or its brightness (0-31)."""
        size = len(self._order)
        shown = []
        for at in range(0, len(self.wire), size):
            taken = dict(zip(self._chip_order, self.wire[at : at + size], strict=True))
            led = tuple(taken[color] for color in "RGB")
            if "W" in taken:
                led += (taken["W"],)
            if "L" in taken:
                led += (taken["L"] & 31,)
            shown.append(led)
        return shown

    @property
    def refused(self) -> list[str]:
        return self._refused

    def receive(self, data: bytes) -> None:
        for byte in data:
            self._state(byte)

    def _refuse(self, reason: str) -> None:
        self._refused.append(reason)
        self._state = self._header_a

    def _header_a(self, byte: int) -> None:
        self._version = 1
        if byte == ord("A"):
            self._state = self._header_w

    def _header_w(self, byte: int) -> None:
        if byte == ord("w"):
            self._state = self._header_last_a
        elif byte == ord("W") and self._takes_four_channels:
            self._state = self._header_last_a_of_four
        else:
            self._refuse("the header isn't one of AWA")

    @property
    def _takes_four_channels(self) -> bool:
        return self._strip not in ("WS281x", "WS2801")

    def _header_last_a_of_four(self, byte: int) -> None:
        if byte == ord("a"):
            self._version = 3
            self._state = self._header_high
        else:
            self._refuse("the header isn't one of AWA")

    def _header_last_a(self, byte: int) -> None:
        if byte == ord("a"):
            self._state = self._header_high
        elif byte == ord("A"):
            self._version = 2
            self._state = self._header_high
        else:
            self._refuse("the header isn't one of AWA")

    def _header_high(self, byte: int) -> None:
        # frameState.init
        self._index = 0
        self._count = byte * 0x100
        self._header_check = byte
        self._fletcher1 = self._fletcher2 = self._fletcher_ext = 0
        self._position = 0
        self._state = self._header_low

    def _header_low(self, byte: int) -> None:
        self._count += byte
        self._header_check ^= byte ^ 0x55
        self._state = self._header_crc

    def _header_crc(self, byte: int) -> None:
        if byte != self._header_check:
            if self._count == 0x2AA2 and byte in (0x15, 0x35):
                if byte == 0x15:
                    self.said.append(HELLO)
                self._state = self._header_a
            else:
                self._refuse("the LED count doesn't match its check")
            return
        leds = (self._count + 1) & 0xFFFF  # a uint16_t, so 65536 LEDs are none
        if leds > MOST_LEDS:
            self._refuse(f"more than {MOST_LEDS} LEDs")
            return
        if leds != len(self._pixels or []):
            self._pixels = [bytes(len(self._order))] * leds  # base.initLedStrip
        self._color = []
        self._state = self._channel

    def _add_fletcher(self, byte: int) -> None:
        self._fletcher1 = (self._fletcher1 + byte) % 255
        self._fletcher2 = (self._fletcher2 + self._fletcher1) % 255
        self._fletcher_ext = (self._fletcher_ext + (byte ^ self._position)) % 255
        self._position = (self._position + 1) & 0xFF

    def _channel(self, byte: int) -> None:
        """RED, GREEN, BLUE and EXTRA_COLOR_BYTE_4."""
        self._add_fletcher(byte)
        self._color.append(byte)
        if len(self._color) < (4 if self._version == 3 else 3):
            return
        if self._version != 3:
            if self._strip == "APA102":
                self._color.append(0xFF)
            elif "W" in self._order:
                self._color = self._rgb_to_rgbw(*self._color)
        pixels = self._pixels or []
        if self._index < len(pixels):
            pixels[self._index] = self._sent(self._color)
        self._index += 1
        self._color = []
        if self._index < len(pixels):
            return
        self._incoming_calibration = []
        self._state = (
            self._calibration_byte if self._version == 2 else self._check_fletcher1
        )

    def _rgb_to_rgbw(self, red: int, green: int, blue: int) -> list[int]:
        """frameState.rgb2rgbw"""
        whites, reds, greens, blues = self._tables
        white = min(reds[red], greens[green], blues[blue])
        return [
            (red - reds[white]) & 0xFF,
            (green - greens[white]) & 0xFF,
            (blue - blues[white]) & 0xFF,
            whites[white],
        ]

    def _sent(self, color: list[int]) -> bytes:
        """What the strip's driver makes of a color."""
        channels: dict[str, int] = dict(zip("RGBW", color, strict=False))
        if self._strip == "APA102":
            level = channels["W"]
            # The driver of the ESPs puts the start bits before it, the Pico's doesn't.
            channels["L"] = level if self._board == "Pico" else 0xE0 | min(level, 31)
        return bytes(channels[channel] for channel in self._order)

    def _calibration_byte(self, byte: int) -> None:
        """VERSION2_GAIN to VERSION2_BLUE."""
        self._add_fletcher(byte)
        self._incoming_calibration.append(byte)
        if len(self._incoming_calibration) == 4:
            self._state = self._check_fletcher1

    def _check_fletcher1(self, byte: int) -> None:
        if byte == self._fletcher1:
            self._state = self._check_fletcher2
        else:
            self._refuse("the first check byte is wrong")

    def _check_fletcher2(self, byte: int) -> None:
        if byte != self._fletcher2:
            self._refuse("the second check byte is wrong")
        elif self._board == "ESP8266":
            # It knows no third one, and passes over it while it waits for a header.
            self._show()
        else:
            self._state = self._check_fletcher_ext

    def _check_fletcher_ext(self, byte: int) -> None:
        if byte == (0xAA if self._fletcher_ext == 0x41 else self._fletcher_ext):
            self._show()
        else:
            self._refuse("the third check byte is wrong")

    def _show(self) -> None:
        if self._pixels is not None:
            self.wire = b"".join(self._pixels)
            self.frames += 1
        if self._version == 2 and "W" in self._order:
            # After the frame: the calibration is for the next one.
            gain, red, green, blue = self._incoming_calibration
            self.calibration = (gain, red, green, blue)
            self._tables = [_table(factor) for factor in self.calibration]
        self._state = self._header_a


def _table(factor: int) -> list[int]:
    """calibrationConfig.prepareCalibration"""
    return [(factor * level + 0x7F) // 0xFF for level in range(256)]
