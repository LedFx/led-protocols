"""Hue sender: an entertainment area, over an encrypted session with the bridge."""

from ipaddress import IPv4Address, IPv6Address, ip_address

from led_protocols import _native
from led_protocols._destination import a_light
from led_protocols._sender import Sender, _whole_frame, _wire, override
from led_protocols._validation import _hue_layout, _integer, _seconds
from led_protocols.frames import Frame


class HueSender(Sender):
    """One entertainment area of a Philips Hue bridge, over DTLS.

    host is the bridge's numeric address: no name is looked up. channel_ids is a tuple with
    the number of each channel of the area, and a frame has one LED for each, in this order.
    More than 20 go out in several messages.

    psk_identity is the bridge's "hue-application-id" for your program, which is not its
    application key. client_key are the 16 bytes that the bridge gave with that key, and
    entertainment_id is the UUID of the area. Your program starts the area over HTTPS
    before it calls connect(), and stops it afterwards. sequence stands in every message.

    Call service() every service_interval seconds while the picture stands still: a bridge
    ends the session after 10 seconds without a message.

    send_timeout and close_timeout are in seconds. Call connect() again after a send() or
    service() that raised an OSError: the sender keeps the key in memory until close(),
    which overwrites the sender's own copies. docs/protocols/hue.md says what can stay.
    """

    _engine: _native.HueEngine
    service_interval: float | None = 0.04

    def __init__(
        self,
        host: str | IPv4Address | IPv6Address,
        channel_ids: tuple[int, ...],
        *,
        psk_identity: bytes,
        client_key: bytes,
        entertainment_id: str,
        port: int = 2100,
        sequence: int = 0,
        send_timeout: float = 0.2,
        close_timeout: float = 0.2,
    ) -> None:
        address = a_light(ip_address(host) if isinstance(host, str) else host)
        _integer(port, "port", 1, 65535)
        for secret in (psk_identity, client_key):
            if not isinstance(secret, bytes):
                raise TypeError("credentials must be bytes")
            if not 1 <= len(secret) <= 65535:
                raise ValueError("invalid credential length")
        identifier = _hue_layout(entertainment_id, channel_ids, sequence)
        for timeout, name in (
            (send_timeout, "send_timeout"),
            (close_timeout, "close_timeout"),
        ):
            if not _seconds(timeout, name):
                raise ValueError(f"{name} must be more than 0")
        self._host = address
        self.pixel_count = len(channel_ids)
        self._engine = _native.HueEngine(
            address,
            port,
            psk_identity,
            client_key,
            identifier,
            bytes(channel_ids),
            sequence,
            send_timeout,
            close_timeout,
            _wire.get().clock,
        )

    @override
    def connect(self, timeout: float = 5.0) -> None:
        """Open the session, for timeout seconds at most. See Sender.connect().

        Does nothing while there is one. 0 seconds are never enough for a new one. Raises TimeoutError if the bridge doesn't answer in
        time, as it does for an area that isn't started, and ConnectionError if it refuses.
        Both may be tried again. close() in another thread ends the wait.
        """
        self._engine.connect(_seconds(timeout, "timeout"))

    def send(self, frame: Frame) -> bool:
        """Send one frame. Always True: each frame goes out. See Sender.send().

        Raises RuntimeError before connect(). Raises ConnectionError when the session has
        ended, and TimeoutError after a wait of send_timeout for another thread or for the
        system. A frame that need not wait is sent, however long that takes.
        """
        if not self._engine.send_common(frame):
            self._engine.send(_whole_frame(frame, self.pixel_count, 3, rows=True))
        return True
