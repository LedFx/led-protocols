"""Owned Yeelight UDP session for one color, paced, with a token of its own."""

import time
from collections.abc import Callable
from ipaddress import IPv4Address, IPv6Address
from typing import Self

from led_protocols import _native
from led_protocols._destination import socket_destination
from led_protocols._validation import YeelightMethod, _integer, _yeelight_method
from led_protocols.encoders import _rgb
from led_protocols.frames import Frame


class YeelightSender:
    """One color for one light of a Yeelight lamp, over a UDP session of its own.

    ``method`` is the lamp's command for a color, and decides which light it is for. Take
    the first that the lamp lists as supported: ``bg_set_scene`` or ``bg_set_rgb`` for the
    light at its back, else ``set_scene`` for the lamp itself.

    A frame has one pixel. Finite levels clamp to 0..255, then truncate. They go out as
    the color at full strength and a brightness of 1 to 100 percent, without a fade.
    Black switches the light off, and the next color switches it on.

    Call ``open_session`` first, and again when the lamp has forgotten the session.
    ``send`` keeps to 20 messages a second and keeps the session alive. Finding the
    lamp, and its state afterwards, stay with the caller.
    """

    def __init__(
        self,
        *,
        destination: str | IPv4Address | IPv6Address,
        port: int = 55444,
        method: YeelightMethod,
    ) -> None:
        self._setup(destination, port, method, "socket", time.monotonic)

    def _setup(
        self,
        destination: str | IPv4Address | IPv6Address,
        port: int,
        method: YeelightMethod,
        mode: str,
        clock: Callable[[], float],
    ) -> None:
        _integer(port, "port", 1, 65535)
        self._clock = clock
        self._engine = _native.YeelightEngine(
            socket_destination(destination, port), _yeelight_method(method), mode
        )

    @classmethod
    def _test_sender(
        cls,
        *,
        destination: str | IPv4Address | IPv6Address = "127.0.0.1",
        port: int = 55444,
        method: YeelightMethod,
        mode: str = "capture",
        clock: Callable[[], float] = time.monotonic,
    ) -> Self:
        sender = cls.__new__(cls)
        sender._setup(destination, port, method, mode, clock)
        return sender

    def open_session(self) -> None:
        """Ask the lamp for a session, without waiting for the answer.

        ``has_session`` tells when it is here. The question or the answer can get lost:
        ask again after a second. An open session goes on until the new one is here.

        The lamp takes a session's messages only from the socket that asked for it, so
        one that was opened elsewhere can't be used. Raises what ``send`` raises.
        """
        self._engine.open_session()

    def has_session(self) -> bool:
        """Read the lamp's answers. True once it has opened a session.

        It stays true if the lamp then forgets the session: see
        ``unanswered_keep_alives``. Raises what ``send`` raises.
        """
        return self._engine.has_session()

    def send(self, frame: Frame) -> bool:
        """Show one frame, of one pixel.

        Returns whether it went out. It does not without a session, if the lamp got one
        less than 50 ms before, or if it has this color already. The lamp answers no
        frame, so the same color is sent again after 1.25 seconds. Keep calling this,
        also while nothing changes: it sends the keep-alive every 10 seconds too.

        Raises ConnectionRefusedError when the receiver's port is closed, and
        OSError with errno EHOSTUNREACH or ENETUNREACH when its host or network
        cannot be reached. The frame is then not, or not completely, sent. The OS
        may notice only on a later send, so one that succeeds does not prove that the
        receiver is there, and the first after it is back can still raise.
        """
        now = self._clock()
        sent = self._engine.send_common(frame, now)
        if sent is not None:
            return sent
        normalized, kind, _ = _rgb(frame, 1, "clip")
        return self._engine.send(normalized, kind, now)

    @property
    def unanswered_keep_alives(self) -> int:
        """How many keep-alives in a row the lamp has not answered yet.

        A lamp forgets a session when it loses power or when a fifth one opens, and
        then ignores its frames. The specification has the caller open a new one after
        more than 4. ``send`` and ``has_session`` read the answers.
        """
        return self._engine.unanswered

    def close(self) -> None:
        """Close the socket. The light keeps its last color."""
        self._engine.close()

    @property
    def closed(self) -> bool:
        return self._engine.closed
