"""What senders have in common: their class, and how the stateful ones work."""

import sys
from abc import ABC, abstractmethod
from collections.abc import Callable, Generator
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
from ipaddress import IPv4Address, IPv6Address
from typing import TYPE_CHECKING, ClassVar, Literal, Protocol, Self, TypeAlias

import numpy as np

from led_protocols import _native
from led_protocols._destination import SocketDestination, socket_destination
from led_protocols._validation import _choice, _color, _integer, _levels
from led_protocols.frames import Frame

if sys.version_info >= (3, 12):
    from typing import override
else:

    def override(method: Callable[..., None]) -> Callable[..., None]:
        """Python 3.11 has none."""
        return method


Host: TypeAlias = str | IPv4Address
ColorOrder = Literal["RGB", "RBG", "GRB", "GBR", "BRG", "BGR"]
WhiteMode = Literal["zero", "brighter", "accurate", "given"]


@dataclass(frozen=True)
class Wire:
    """For tests: what senders do with their datagrams, and the time they go by.

    mode is "socket", "capture", which keeps the datagrams, or "discard". receiver is an
    address of this computer that gets them in place of the host. clock gives seconds.
    """

    mode: str = "socket"
    backend: str = "batched"
    batch_size: int = 64
    receiver: SocketDestination | None = None
    clock: Callable[[], float] | None = None


_NETWORK = Wire()
_wire: ContextVar[Wire] = ContextVar("_wire", default=_NETWORK)


@contextmanager
def _on_wire(wire: Wire) -> Generator[None]:
    """For tests: the senders made in this block use the wire."""
    before = _wire.set(wire)
    try:
        yield
    finally:
        _wire.reset(before)


class _Engine(Protocol):
    def connect(self) -> object: ...
    def service(self) -> bool: ...
    def close(self, blackout: bool) -> None: ...
    @property
    def connected(self) -> bool: ...
    @property
    def closed(self) -> bool: ...
    def _test_hold_lock(self, gate: _native._TestLockGate) -> None: ...


class Sender(ABC):
    """Sends frames to one light. Threads can share it: its calls wait for each other.

    with connects it, and closes it at the end:

        with DDPSender("192.0.2.10", 100) as light:
            light.send(frame)

    pixel_count is the number of LEDs in a frame. service_interval is how often, in
    seconds, service() has to be called at least, or None if the light needs no service.
    """

    pixel_count: int
    service_interval: float | None = None
    _host: Host | IPv6Address

    if TYPE_CHECKING:
        # Read-only, so that each sender can name its own engine.
        @property
        def _engine(self) -> _Engine: ...

    def __new__(cls, host: Host | IPv6Address, *_: object, **__: object) -> Self:
        # Before the other arguments: calls from before 0.13 began with the count.
        if not isinstance(host, (str, IPv4Address, IPv6Address)):
            raise TypeError(
                f"{cls.__name__} takes the light's address first: host must be a str or "
                f"IPv4Address, not {type(host).__name__}"
            )
        return super().__new__(cls)

    @abstractmethod
    def send(self, frame: Frame) -> bool:
        """Send one frame. Returns whether something went out.

        Raises ConnectionRefusedError when the light's port is closed, and OSError
        with errno EHOSTUNREACH or ENETUNREACH when its host or network cannot be
        reached. The frame is then not, or not completely, sent. The OS may notice only
        on a later send, so one that succeeds does not prove that the light is there,
        and the first after it is back can still raise.
        """

    def connect(self, timeout: float = 5.0) -> None:
        """Open the way to the light, as the first send does too.

        Only Hue and Yeelight have a session. There connect() waits for the light, for
        timeout seconds at most, and then raises TimeoutError. send() doesn't do this by
        itself. When the session has ended, connect() opens a new one.
        """
        self._engine.connect()

    def service(self) -> None:
        """Keep the light awake: send the last frame again if that is due.

        Or the newest one that send had to drop, as soon as the light can take it.

        Does nothing before the first frame and after close(). Raises what send raises.
        """
        self._engine.service()

    def close(self, *, blackout: bool = False) -> None:
        """Wait for a call of another thread, and end the sender for good.

        The light keeps what it shows. With blackout it gets one dark picture first, and
        an error about that is not raised.
        """
        self._engine.close(blackout)

    @property
    def connected(self) -> bool:
        return self._engine.connected

    @property
    def closed(self) -> bool:
        return self._engine.closed

    def __enter__(self) -> Self:
        try:
            self.connect()
        except BaseException:
            self.close()
            raise
        return self

    def __exit__(self, *_: object) -> None:
        self.close()

    def __repr__(self) -> str:
        name, leds = type(self).__name__, self.pixel_count
        return f"{name}({str(self._host)!r}, {leds} LED{'s' if leds > 1 else ''})"


def _whole_frame(frame: Frame, leds: int, channels: int, *, rows: bool) -> Frame:
    """A frame as the engines take it. With rows, an array has one for each LED."""
    if isinstance(frame, (bytes, bytearray, memoryview)):
        view = memoryview(frame)
        if not view.c_contiguous or view.format != "B":
            raise ValueError("a memoryview must have contiguous unsigned bytes")
        size = view.nbytes
    elif isinstance(frame, np.ndarray):
        size = frame.size
    else:
        raise TypeError("frame must be an ndarray or byte buffer")
    if size != leds * channels:
        need = "1 LED needs" if leds == 1 else f"{leds} LEDs need"
        raise ValueError(f"{need} {leds * channels} values, not {size}")
    if not isinstance(frame, np.ndarray):
        return frame
    if rows and frame.shape != (leds, channels):
        raise ValueError(
            f"an array for {leds} LEDs has the shape ({leds}, {channels}), "
            f"not {frame.shape}"
        )
    return _levels(frame)[0]


class _PacketSender(Sender):
    """DDP and OPC: every frame is a picture of its own."""

    _engine: _native.PacketEngine
    _protocol: ClassVar[Literal["ddp", "opc"]]
    _channels: int

    def _open(
        self,
        host: Host,
        pixel_count: int,
        most: int,
        port: int,
        identifier: int,
        color_order: ColorOrder = "RGB",
        white_mode: WhiteMode | None = None,
    ) -> None:
        _choice(color_order, "color_order", ColorOrder)
        if white_mode is not None:
            _choice(white_mode, "white_mode", WhiteMode)
        _integer(pixel_count, "pixel_count", 1, most)
        _integer(port, "port", 1, 65535)
        self._host = host
        self.pixel_count = pixel_count
        self._channels = 4 if white_mode == "given" else 3
        wire = _wire.get()
        self._engine = _native.PacketEngine(
            self._protocol,
            pixel_count,
            socket_destination(host, port),
            identifier,
            color_order,
            white_mode,
            self.service_interval,
            wire.mode,
            wire.backend,
            wire.batch_size,
            wire.receiver,
            wire.clock,
        )

    def send(self, frame: Frame) -> bool:
        """Send one frame. Always True: each frame goes out. See Sender.send()."""
        if not self._engine.send_common(frame):
            rows = self._protocol == "opc"
            self._engine.send(
                _whole_frame(frame, self.pixel_count, self._channels, rows=rows)
            )
        return True


class _StatefulSender:
    _protocol: ClassVar[str]

    def send(self, frame: Frame, now: float | None = None) -> bool:
        """Send one frame, unless it is suppressed as unchanged.

        Returns True when something was sent, also if that was only the repeat of an
        unchanged frame, and False when the frame was suppressed. now is the time in
        seconds, by default that of time.monotonic(). Callers that give it must use one
        clock for all frames.

        Raises ConnectionRefusedError when the receiver's port is closed, and
        OSError with errno EHOSTUNREACH or ENETUNREACH when its host or network
        cannot be reached. The frame is then not, or not completely, sent. The OS
        may notice only on a later send, so one that succeeds does not prove that the
        receiver is there, and the first after it is back can still raise.
        """
        sent = self._engine.send_common(frame, now)
        if sent is None:
            from led_protocols.original import original

            normalized, kind = original(frame, self.channel_count)
            sent = self._engine.send(normalized, kind, now)
        return sent

    def close(self) -> None:
        self._engine.close()

    @property
    def closed(self) -> bool:
        return self._engine.closed

    def _initialize_stateful(
        self,
        *,
        destination: str | IPv4Address | IPv6Address,
        port: int,
        pixel_count: int,
        mode_name: str,
        paths: list[bytes],
        timeout: int,
        minimise: bool,
        interval: float | None,
        mode: str,
        backend: str,
        batch_size: int,
        override_destination: SocketDestination | None,
        rgb_order: str = "RGB",
        white_mode: str = "None",
    ) -> None:
        _integer(
            pixel_count,
            "pixel_count",
            1,
            1_000_000 if self._protocol == "osc" else 65536,
        )
        _integer(port, "port", 1, 65535)
        _integer(timeout, "timeout", 1, 255)
        _color(rgb_order, white_mode)
        self.channel_count = pixel_count * 3
        address = socket_destination(destination, port)
        self._engine = _native.StatefulEngine(
            self._protocol,
            pixel_count,
            address,
            mode_name,
            paths,
            timeout,
            minimise,
            interval,
            mode,
            backend,
            batch_size,
            override_destination,
            rgb_order,
            white_mode,
        )
