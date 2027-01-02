"""Twinkly sender: real-time frames over UDP, with a token that can be renewed."""

from typing import Literal

from led_protocols import _native
from led_protocols._destination import socket_destination
from led_protocols._sender import Host, Sender, _whole_frame, _wire
from led_protocols._validation import _choice, _integer
from led_protocols.frames import Frame

MAX_PIXELS = 1_000_000

LedProfile = Literal["RGB", "RGBW"]


def _token(token: bytes) -> bytes:
    """Check a token without ever naming it in the error."""
    if not isinstance(token, bytes):
        raise TypeError("token must be bytes")
    if len(token) != 8:
        raise ValueError("token must be the 8 decoded bytes of the login's token")
    return token


class TwinklySender(Sender):
    """Real-time frames for one Twinkly light, over UDP.

    token is the login's, decoded from base64 to 8 bytes. version is that of the frames:
    3 from firmware 2.4.14 on, 2 for generation II up to firmware 2.4.6, and 1 for
    generation I, which takes at most 255 LEDs.

    led_profile is what the light says of itself. With "RGBW" a frame has four values for
    each LED: red, green, blue and white.

    source_pixels is a tuple with the frame's LED for each LED of the light, counted along
    its cable. It may name one twice and leave some out. None is the frame as it is.

    The login, the real-time mode, the pace and watching the light stay with the caller.
    The light leaves the real-time mode some time after the last frame.
    """

    _engine: _native.TwinklyEngine
    service_interval: float | None = 1.0

    def __init__(
        self,
        host: Host,
        pixel_count: int,
        *,
        token: bytes,
        version: int = 3,
        port: int = 7777,
        led_profile: LedProfile = "RGB",
        source_pixels: tuple[int, ...] | None = None,
    ) -> None:
        _integer(version, "version", 1, 3)
        _integer(port, "port", 1, 65535)
        _integer(pixel_count, "pixel_count", 1, MAX_PIXELS)
        _choice(led_profile, "led_profile", LedProfile)
        if source_pixels is not None:
            if not isinstance(source_pixels, tuple):
                raise TypeError("source_pixels must be an immutable tuple")
            for pixel in source_pixels:
                _integer(pixel, "source pixel", 0, pixel_count - 1)
        self._host = host
        self.pixel_count = pixel_count
        self._channels = len(led_profile)
        wire = _wire.get()
        self._engine = _native.TwinklyEngine(
            socket_destination(host, port),
            version,
            _token(token),
            pixel_count,
            source_pixels,
            self._channels,
            wire.mode,
            wire.backend,
            wire.batch_size,
            wire.receiver,
            wire.clock,
        )

    def send(self, frame: Frame) -> bool:
        """Send one frame. Always True: each frame goes out. See Sender.send().

        The light shows each fragment of a version 3 frame as it arrives, so one
        that fails part of the way through has changed some of its LEDs.
        """
        if not self._engine.send_common(frame):
            self._engine.send(
                _whole_frame(frame, self.pixel_count, self._channels, rows=True)
            )
        return True

    def set_token(self, token: bytes) -> None:
        """Use a new login's token from the next frame on, on the same socket.

        Waits for a frame being sent: no frame goes out with two tokens.
        """
        self._engine.set_token(_token(token))
