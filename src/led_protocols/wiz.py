"""WiZ sender: one color for a lamp, or up to 12 runs of its segments."""

from led_protocols import _native
from led_protocols._destination import socket_destination
from led_protocols._sender import Host, Sender, _whole_frame, _wire
from led_protocols._validation import _integer
from led_protocols.frames import Frame

MAX_RUNS = 12


def _key(key: bytes | None) -> bytes | None:
    """Check a key without ever naming it in the error."""
    if key is None:
        return None
    if not isinstance(key, bytes):
        raise TypeError("key must be bytes")
    if len(key) != 16:
        raise ValueError("key must be the 16 bytes that its 32 hex digits stand for")
    return key


class WizSender(Sender):
    """Colors for one WiZ lamp, over UDP.

    Without run_widths the lamp shows one color, and a frame is one pixel. A lamp
    with segments shows up to 12 runs of color: run_widths has how many segments
    each run covers, from the start of the lamp, and a frame is one pixel for each run.
    Segments after the last run stay dark. scene_id is the custom mode the runs are
    sent as. If the WiZ app has saved a mode under that number, the lamp shows that one.

    min_dimming is the least brightness the lamp takes, in percent: minDimLevel
    in its getModelConfig, or 10 if it doesn't say.

    A lamp refuses a color of zeros. So a black frame shows the least light it has, or
    switches it off if off_for_black is true. Keep that false for firmware 1.39.1,
    which is reported to stop answering after an off until its power is cut. Runs need
    neither: they can be dark while the lamp is on. close(blackout=True) always switches
    the lamp off.

    key is for a lamp that only takes signed requests: the 16 bytes of its home's
    udp_signing_key. The lamp refuses a signature that is about a minute old, so
    the clock of this computer has to be right.

    frames_per_second is at most 30. Finding the lamp, its limits and its key stay with
    the caller.
    """

    _engine: _native.WizEngine
    service_interval: float | None = 1.0

    def __init__(
        self,
        host: Host,
        *,
        port: int = 38899,
        run_widths: tuple[int, ...] | None = None,
        scene_id: int = 258,
        min_dimming: int = 10,
        off_for_black: bool = False,
        key: bytes | None = None,
        frames_per_second: int = 20,
    ) -> None:
        _integer(port, "port", 1, 65535)
        if run_widths is not None:
            if not isinstance(run_widths, tuple):
                raise TypeError("run_widths must be an immutable tuple")
            if not 1 <= len(run_widths) <= MAX_RUNS:
                raise ValueError(f"run_widths must have 1 to {MAX_RUNS} widths")
            for width in run_widths:
                _integer(width, "run width", 1, 255)
        _integer(scene_id, "scene_id", 256, 65535)
        _integer(min_dimming, "min_dimming", 1, 100)
        if not isinstance(off_for_black, bool):
            raise TypeError("off_for_black must be a bool")
        _integer(frames_per_second, "frames_per_second", 1, 30)
        self._host = host
        self.pixel_count = 1 if run_widths is None else len(run_widths)
        wire = _wire.get()
        self._engine = _native.WizEngine(
            socket_destination(host, port),
            run_widths,
            scene_id,
            min_dimming,
            off_for_black,
            _key(key),
            frames_per_second,
            wire.mode,
            wire.backend,
            wire.batch_size,
            wire.receiver,
            wire.clock,
        )

    def send(self, frame: Frame) -> bool:
        """Send one frame, of one pixel or of one for each run. See Sender.send().

        Returns False, and sends nothing, when the frame comes sooner than
        frames_per_second allows, or shows what the lamp was told less than a second
        ago. Send the next one as usual: a frame that stays the same goes out once a
        second, as the lamp may have missed it.
        """
        sent = self._engine.send_common(frame)
        if sent is None:
            sent = self._engine.send(
                _whole_frame(frame, self.pixel_count, 3, rows=True)
            )
        return sent

    @property
    def refusal(self) -> int | None:
        """The error number in the lamp's last answer that send has read.

        None if it took the frame, or has not answered. -32602 is a lamp that wants
        signed requests and got none, or a picture it doesn't take. -32605 is a wrong
        key, or a clock that is wrong.
        """
        return self._engine.refusal
