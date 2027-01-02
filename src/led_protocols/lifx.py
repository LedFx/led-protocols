"""LIFX sender for strips and tiles, paced by their acknowledgements."""

import secrets

from led_protocols import _native
from led_protocols._destination import socket_destination
from led_protocols._sender import Host, Sender, _whole_frame, _wire
from led_protocols._validation import _integer
from led_protocols.frames import Frame

MAX_PIXELS = 1_000_000


class LifxSender(Sender):
    """Frames for one LIFX strip or tile device, over UDP.

    serial is the light's 6 bytes. source names this sender to the light, which copies it
    into its answers. None chooses one at random.

    tile_size is the (width, height) of each tile, or None for a strip, which must support
    extended multizone messages.

    source_pixels is a tuple with the frame's LED for each LED of the light, tile by tile
    and row by row, or None for one that stays dark. It may name one twice and leave some
    out. Without source_pixels the light shows the frame in its own order.

    The light keeps the last frame. service() is for the newest one that send had to drop,
    which goes out once the light has caught up.

    Colors go out as hue, saturation and brightness at 3500 kelvin, without a fade. Finding
    the light, its power and its layout stay with the caller.
    """

    _engine: _native.LifxEngine
    # After that long a frame without an answer no longer holds up the next one.
    service_interval: float | None = 1.0

    def __init__(
        self,
        host: Host,
        pixel_count: int,
        *,
        serial: bytes,
        source: int | None = None,
        tile_size: tuple[int, int] | None = None,
        source_pixels: tuple[int | None, ...] | None = None,
        port: int = 56700,
    ) -> None:
        _integer(port, "port", 1, 65535)
        if not isinstance(serial, bytes):
            raise TypeError("serial must be bytes")
        if len(serial) != 6:
            raise ValueError("serial must be 6 bytes")
        if source is None:
            source = 2 + secrets.randbelow(2**32 - 2)
        # To a light 0 and 1 are programs that give no number of their own.
        _integer(source, "source", 2, 2**32 - 1)
        if tile_size is not None:
            if not isinstance(tile_size, tuple):
                raise TypeError("tile_size must be an immutable tuple")
            if len(tile_size) != 2:
                raise ValueError("tile_size must be a width and a height")
            _integer(tile_size[0], "tile width", 1, 64)
            _integer(tile_size[1], "tile height", 1, 255)
        _integer(pixel_count, "pixel_count", 1, MAX_PIXELS)
        if source_pixels is not None:
            if not isinstance(source_pixels, tuple):
                raise TypeError("source_pixels must be an immutable tuple")
            for pixel in source_pixels:
                if pixel is not None:
                    _integer(pixel, "source pixel", 0, pixel_count - 1)
        if tile_size is not None:
            name, leds = "pixel_count", pixel_count
            if source_pixels is not None:
                name, leds = "source_pixels", len(source_pixels)
            tile = tile_size[0] * tile_size[1]
            if leds % tile:
                raise ValueError(f"{name} must fill whole tiles of {tile}")
        self._host = host
        self.pixel_count = pixel_count
        wire = _wire.get()
        self._engine = _native.LifxEngine(
            socket_destination(host, port),
            serial,
            source,
            tile_size,
            pixel_count,
            source_pixels,
            wire.mode,
            wire.backend,
            wire.batch_size,
            wire.receiver,
            wire.clock,
        )

    def send(self, frame: Frame) -> bool:
        """Send one frame, unless the light is behind. See Sender.send().

        Returns False, and drops the frame, when the light has yet to acknowledge two
        frames of the last second. Send the next one as usual, or call service() for this.
        """
        sent = self._engine.send_common(frame)
        if sent is None:
            sent = self._engine.send(
                _whole_frame(frame, self.pixel_count, 3, rows=True)
            )
        return sent
