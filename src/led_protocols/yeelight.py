"""Yeelight sender: one color, over a UDP session of its own."""

import time

from led_protocols import _native
from led_protocols._destination import socket_destination
from led_protocols._sender import Host, Sender, _whole_frame, _wire, override
from led_protocols._validation import (
    YeelightMethod,
    _integer,
    _seconds,
    _yeelight_method,
)
from led_protocols.frames import Frame


class YeelightSender(Sender):
    """One color for one light of a Yeelight lamp, over UDP.

    method is the lamp's command for a color, and decides which light it is for. Take the
    first that the lamp lists as supported: "bg_set_scene" or "bg_set_rgb" for the light at
    its back, else "set_scene" for the lamp itself.

    A frame has one pixel. It goes out as the color at full strength and a brightness of 1
    to 100 percent, without a fade. Black switches the light off, and the next color
    switches it on.

    Call connect() first, and again when connected is False. It reads the lamp's answers,
    and is False when two keep-alives in a row have none or the lamp can't be reached. It
    never raises: the error comes with the next call. send() and service() keep the
    session alive. Finding the lamp, and its state afterwards, stay with the caller.
    """

    _engine: _native.YeelightEngine
    service_interval: float | None = 1.5

    def __init__(
        self, host: Host, *, method: YeelightMethod, port: int = 55444
    ) -> None:
        _integer(port, "port", 1, 65535)
        self._host = host
        self.pixel_count = 1
        wire = _wire.get()
        self._engine = _native.YeelightEngine(
            socket_destination(host, port),
            _yeelight_method(method),
            wire.mode,
            wire.backend,
            wire.batch_size,
            wire.receiver,
            wire.clock,
        )

    @override
    def connect(self, timeout: float = 5.0) -> None:
        """Ask the lamp for a session, and wait for the answer. See Sender.connect().

        Raises TimeoutError if it isn't here in time. With timeout 0 this asks and doesn't
        wait: pass over the TimeoutError, and connected tells when the answer is here.
        Nothing happens while there is a session, and the lamp is asked at most once a
        second: so call it as often as you like.

        Frames go on in the old session until the new one is here. Raises what send raises.
        """
        until = time.monotonic() + _seconds(timeout, "timeout")
        while not self._engine.connect():
            left = until - time.monotonic()
            if left <= 0:
                raise TimeoutError('no answer from the lamp: is its "LAN Control" on?')
            time.sleep(min(left, 0.01))

    def send(self, frame: Frame) -> bool:
        """Show one frame, of one pixel. See Sender.send().

        Returns whether it went out. It does not before the lamp has answered connect(), if
        that would be more than 20 messages a second on average, or if the lamp has this
        color already. After a pause two may go out at once. The lamp answers no frame, so
        the same color is sent again after 1.2 seconds.

        Raises RuntimeError if connect() was never called.
        """
        sent = self._engine.send_common(frame)
        if sent is None:
            sent = self._engine.send(_whole_frame(frame, 1, 3, rows=True))
        return sent
