"""A LIFX strip or a chain of tiles on the LAN.

A port of the handlers of lifx-emulator for the messages that set colors, in
packages/lifx-emulator-core/src/lifx_emulator: LifxHeader.unpack() in protocol/header.py,
_update_zones() in handlers/multizone_handlers.py, _write_rect() and _copy_rect() in
handlers/tile_handlers.py. Copyright Avi Miller, UPL-1.0.
"""

import struct

ACKNOWLEDGEMENT = 45
EXTENDED_SET_COLOR_ZONES = 510
SET_64 = 715
COPY_FRAME_BUFFER = 716
PAYLOADS = {
    EXTENDED_SET_COLOR_ZONES: 8 + 82 * 8,
    SET_64: 10 + 64 * 8,
    COPY_FRAME_BUFFER: 15,
}
NO_APPLY, APPLY, APPLY_ONLY = range(3)

Color = tuple[int, ...]
DARK: Color = (0, 0, 0, 3500)


def colors_of(data: bytes) -> list[Color]:
    """Hue, saturation, brightness and kelvin"""
    return list(struct.iter_unpack("<4H", data))


def rgb(color: Color) -> tuple[int, ...]:
    """The color of an LED. LIFX's numbers go from 0 to 65535, a hue around the circle."""
    hue, saturation, brightness = (part / 65535 for part in color[:3])
    made = []
    for first in (5, 3, 1):
        # How far the hue is from this color: 1 within a sixth, 0 beyond a third.
        near = min(1.0, max(0.0, abs((hue * 6 + first + 1) % 6 - 3) - 1))
        made.append(round(255 * brightness * (1 - saturation * (1 - near))))
    return tuple(made)


class LifxLight:
    """One tile size makes a chain of tiles, none a strip with extended messages."""

    def __init__(
        self, leds: int, serial: bytes, tile_size: tuple[int, int] | None = None
    ) -> None:
        self.refused: list[str] = []
        self.serial = serial
        self.width, self.height = tile_size or (leds, 1)
        pixels = self.width * self.height
        self.tiles = leds // pixels
        self._is_strip = tile_size is None
        # Buffer 0 is the one that shows.
        self._buffers = [[[DARK] * pixels for _ in range(self.tiles)] for _ in range(8)]
        self._pending: dict[int, Color] = {}

    @property
    def colors(self) -> list[Color]:
        return [color for tile in self._buffers[0] for color in tile]

    @property
    def leds(self) -> list[tuple[int, ...]]:
        return [rgb(color) for color in self.colors]

    def receive(self, data: bytes) -> bytes | None:
        """What the light answers, if it does."""
        if len(data) < 36:
            return self.refused.append("no header")
        size, flags, source, target = struct.unpack_from("<HHIQ", data)
        if flags & 0xFFF != 1024 or flags >> 14 or not flags & 1 << 12:
            return self.refused.append("protocol")
        if size != len(data):
            return self.refused.append("size")
        to_all = bool(flags & 1 << 13) or target == 0
        if not to_all and data[8:14] != self.serial:
            return self.refused.append("serial")
        kind = int.from_bytes(data[32:34], "little")
        mine = (
            (EXTENDED_SET_COLOR_ZONES,)
            if self._is_strip
            else (SET_64, COPY_FRAME_BUFFER)
        )
        if kind not in mine:
            return self.refused.append(f"message {kind}")
        if len(data) != 36 + PAYLOADS[kind]:
            return self.refused.append("payload")
        handle = {
            EXTENDED_SET_COLOR_ZONES: self._set_zones,
            SET_64: self._set_64,
            COPY_FRAME_BUFFER: self._copy,
        }[kind]
        handle(data[36:])
        if not data[22] & 2:
            return None
        header = struct.pack("<HHI", 36, 1024 | 1 << 12, source) + self.serial
        return (
            header
            + bytes(9)
            + data[23:24]
            + bytes(8)
            + bytes([ACKNOWLEDGEMENT, 0, 0, 0])
        )

    def _set_zones(self, payload: bytes) -> None:
        """ExtendedSetColorZonesHandler, then _update_zones()"""
        fade, apply, first, count = struct.unpack_from("<IBHB", payload)
        if fade:
            self.refused.append("a fade")
        zones = self._buffers[0][0]
        if apply != APPLY_ONLY:
            for zone, color in enumerate(colors_of(payload[8:])[:count], first):
                if zone < len(zones):
                    self._pending[zone] = color
        if apply != NO_APPLY:
            for zone, color in self._pending.items():
                zones[zone] = color
            self._pending.clear()

    def _targets(self, tile: int, length: int) -> range:
        """_target_tiles()"""
        return range(tile, min(tile + max(1, length), self.tiles))

    def _set_64(self, payload: bytes) -> None:
        """Set64Handler, then _write_rect()"""
        tile, length, buffer, x, y, width, fade = struct.unpack_from("<6BI", payload)
        if fade:
            self.refused.append("a fade")
        if buffer > 7 or not width:
            return self.refused.append("rectangle")
        colors = colors_of(payload[10:])
        for target in self._targets(tile, length):
            pixels = self._buffers[buffer][target]
            for row in range(min(64 // width, self.height - y)):
                for column in range(min(width, self.width - x)):
                    at = (y + row) * self.width + x + column
                    pixels[at] = colors[row * width + column]
        return None

    def _copy(self, payload: bytes) -> None:
        """CopyFrameBufferHandler, then _copy_rect()"""
        tile, length, source, target, *place, fade = struct.unpack_from(
            "<10BI", payload
        )
        from_x, from_y, to_x, to_y, width, height = place
        if fade:
            self.refused.append("a fade")
        if source > 7 or target > 7:
            return self.refused.append("buffer")
        for number in self._targets(tile, length):
            pixels = self._buffers[source][number][:]
            for row in range(min(height, self.height - from_y, self.height - to_y)):
                for column in range(min(width, self.width - from_x, self.width - to_x)):
                    self._buffers[target][number][
                        (to_y + row) * self.width + to_x + column
                    ] = pixels[(from_y + row) * self.width + from_x + column]
        return None
