"""Art-Net senders with cached channel layouts and owned UDP transport."""

import logging
import threading
from dataclasses import dataclass
from ipaddress import IPv4Address, IPv6Address
from typing import Self, cast

import numpy as np
from numpy.typing import NDArray

from led_protocols import _native
from led_protocols._destination import SocketDestination, socket_destination
from led_protocols._validation import (
    _clamped,
    _color,
    _integer,
    _placed_channels,
    _placement,
)
from led_protocols.frames import Frame
from led_protocols.sharing import check_can_share

_LOGGER = logging.getLogger(__name__)

DEFAULT_PORT = 6454


@dataclass(frozen=True, kw_only=True)
class ArtNetLayout:
    """The channels of one light, and what it wants in them.

    The settings are those of ArtNetSender. Lights in the same universe can have another
    packet_size and even_packet_size: see SharedArtNetSender.add().
    """

    pixel_count: int
    universe: int = 0
    packet_size: int = 510
    even_packet_size: bool = True
    dmx_start_address: int = 1
    pixels_per_device: int = 0
    pre_amble: bytes = b""
    post_amble: bytes = b""
    rgb_order: str = "RGB"
    white_mode: str = "None"

    def __post_init__(self) -> None:
        _integer(self.pixel_count, "pixel_count", 1, 32768 * 512)
        _integer(self.universe, "universe", 0, 32767)
        _integer(self.packet_size, "packet_size", 1, 512)
        _integer(self.dmx_start_address, "dmx_start_address", 1, 512)
        _placement(self.pixels_per_device, self.pre_amble, self.post_amble)
        _color(self.rgb_order, self.white_mode)
        if type(self.even_packet_size) is not bool:
            raise TypeError("even_packet_size must be bool")
        if self.channel_positions.stop > 32768 * self.packet_size:
            raise ValueError("Art-Net channel layout exceeds universe 32767")

    @property
    def universes(self) -> tuple[int, ...]:
        last = (self.channel_positions.stop - 1) // self.packet_size
        return tuple(range(self.universe, last + 1))

    @property
    def channel_positions(self) -> range:
        """All channels of the light, counted from the first one of universe 0."""
        first = self.universe * self.packet_size + self.dmx_start_address - 1
        return range(
            first,
            first
            + _placed_channels(
                self.pixel_count,
                self.pixels_per_device,
                self.pre_amble,
                self.post_amble,
                self.white_mode,
            ),
        )

    @property
    def universe_size(self) -> int:
        """packet_size, under the name that it has in sACN."""
        return self.packet_size


# The kind of a frame that is in the light's order already, with white, as bytes.
_READY = 3


def _normalized(frame: Frame, layout: ArtNetLayout) -> tuple[Frame, int]:
    """The frame as the native engine takes it, and which kind that is."""
    from led_protocols.original import original

    if (
        isinstance(frame, np.ndarray)
        and frame.dtype.kind in "buif"
        and not (frame.dtype.isnative and frame.dtype.char in "Bfd")
        and frame.shape == (layout.pixel_count, 3)
    ):
        return _with_white(cast(NDArray[np.number], frame), layout), _READY
    return original(frame, layout.pixel_count * 3)


def _with_white(frame: NDArray[np.number], layout: ArtNetLayout) -> NDArray[np.uint8]:
    """Levels of a rare type as they go out. White comes out of them in that type."""
    rgb = frame[:, ["RGB".index(color) for color in layout.rgb_order]]
    if layout.white_mode == "None":
        return _clamped(rgb)
    white = rgb.min(axis=1, keepdims=True)
    if layout.white_mode == "Zero":
        white = np.zeros_like(white)
    sent = [_clamped(rgb), _clamped(white)]
    if layout.white_mode == "Accurate":
        if frame.dtype.kind == "b":
            raise TypeError("numpy boolean subtract is not supported")
        # Without a sign, as the difference of two integers may not fit their type.
        wide = (rgb, white)
        if frame.dtype.kind == "i":
            wide = (rgb.astype(np.uint64), white.astype(np.uint64))
        with np.errstate(over="ignore", invalid="ignore"):
            rest = wide[0] - wide[1]
        # Infinite light is all white, and infinity less infinity would be NaN.
        sent[0] = _clamped(np.where(rgb == white, 0, rest))
    return np.concatenate(sent, axis=1)


def _log_cleanup_error(error: str | None) -> None:
    if error:
        _LOGGER.warning("Art-Net cleanup failed: %s", error)


class ArtNetPart:
    """One light of a SharedArtNetSender. Its add() makes one."""

    def __init__(
        self,
        sender: "SharedArtNetSender",
        layout: ArtNetLayout,
        native: _native.ArtNetEnginePart,
    ) -> None:
        self.layout = layout
        self._sender = sender
        self._native = native

    def fill(self, frame: Frame) -> None:
        """Put a frame into the light's channels of the next picture. Sends nothing.

        Takes what ArtNetSender.send() takes. Raises RuntimeError once the light is
        removed or the sender closed.
        """
        if not self._native.fill_common(frame):
            self._native.fill(*_normalized(frame, self.layout))

    def remove(self) -> None:
        """Take the light out of the sender, which clears its channels.

        They go dark at once, and the other lights in its universes show their last
        picture once more. If this can't go out, it is logged, and the next send()
        does it. A second call does nothing.
        """
        self._sender._remove(self._native)


class SharedArtNetSender:
    """One Art-Net output for several lights, which can share universes.

    add() gives each light a part of its own to fill. send() then sends all of them as
    one picture, with one packet for each universe.
    """

    def __init__(
        self,
        *,
        destination: str | IPv4Address | IPv6Address,
        port: int = DEFAULT_PORT,
        broadcast: bool = False,
        sync: bool = False,
    ) -> None:
        self._setup(destination=destination, port=port, broadcast=broadcast, sync=sync)

    def _setup(
        self,
        *,
        destination: str | IPv4Address | IPv6Address,
        port: int,
        broadcast: bool,
        sync: bool,
        mode: str = "socket",
        backend: str = "batched",
        batch_size: int = 64,
        override_destination: SocketDestination | None = None,
    ) -> None:
        _integer(port, "port", 1, 65535)
        if type(broadcast) is not bool or type(sync) is not bool:
            raise TypeError("broadcast and sync must be bool")
        # For adding and removing. The engine has a lock of its own.
        self._lock = threading.Lock()
        self._layouts: dict[_native.ArtNetEnginePart, ArtNetLayout] = {}
        self._engine = _native.ArtNetEngine(
            socket_destination(destination, port),
            broadcast,
            sync,
            mode,
            backend,
            batch_size,
            override_destination,
        )

    @classmethod
    def _test_sender(
        cls,
        *,
        destination: str | IPv4Address | IPv6Address,
        port: int = DEFAULT_PORT,
        broadcast: bool = False,
        sync: bool = False,
        mode: str,
        backend: str = "batched",
        batch_size: int = 64,
        override_destination: SocketDestination | None = None,
    ) -> Self:
        sender = cls.__new__(cls)
        sender._setup(
            destination=destination,
            port=port,
            broadcast=broadcast,
            sync=sync,
            mode=mode,
            backend=backend,
            batch_size=batch_size,
            override_destination=override_destination,
        )
        return sender

    def add(self, layout: ArtNetLayout) -> ArtNetPart:
        """Add a light. It shows nothing before its first frame.

        The packets of a universe are as long as the largest packet_size in it needs, and
        even if one light wants that. They don't get shorter when a light goes, unless it
        was the last one in the universe.

        Raises ChannelsTaken if another light has some of its channels.
        """
        with self._lock:
            for other in self._layouts.values():
                check_can_share(layout, other)
            native = self._engine.add(
                layout.pixel_count,
                layout.universe,
                layout.packet_size,
                layout.even_packet_size,
                layout.dmx_start_address,
                min(layout.pixels_per_device, layout.pixel_count),
                layout.pre_amble,
                layout.post_amble,
                layout.rgb_order,
                layout.white_mode,
            )
            self._layouts[native] = layout
        return ArtNetPart(self, layout, native)

    def _remove(self, native: _native.ArtNetEnginePart) -> None:
        with self._lock:
            if self._layouts.pop(native, None) is not None:
                _log_cleanup_error(native.remove())

    def send(self) -> None:
        """Send one picture of all lights. One without a new frame shows its last.

        Raises what ArtNetSender.send() raises for a receiver that is gone.
        """
        self._engine.send()

    def close(self, blackout: bool = True) -> None:
        """Turn all lights dark, and close the socket. See ArtNetSender.close()."""
        if not self.closed:
            self._engine.close(blackout)
            _log_cleanup_error(self._engine.cleanup_error())

    @property
    def closed(self) -> bool:
        return self._engine.closed


class ArtNetSender:
    """Cached ArtDmx layout, original-dtype RGBW, and synchronous bounded UDP.

    Logical packet_size is independent of wire padding. Odd lengths with
    even_packet_size=False retain legacy compatibility. The packets of a universe are
    numbered from 1 to 255.
    With sync, an ArtSync packet follows each frame, to the same address, so that the
    receiver shows all universes at once. Not every receiver knows it.
    White comes out of the levels as given, in their own type, and only then they are
    cut off and clamped to 0 to 255. Callers must not mutate input during send.
    For several lights in the same universes there is SharedArtNetSender.
    """

    def __init__(
        self,
        *,
        destination: str | IPv4Address | IPv6Address,
        port: int,
        universe: int,
        packet_size: int,
        even_packet_size: bool,
        dmx_start_address: int,
        pixel_count: int,
        pixels_per_device: int,
        pre_amble: bytes,
        post_amble: bytes,
        rgb_order: str,
        white_mode: str,
        broadcast: bool,
        sync: bool = False,
    ) -> None:
        layout = ArtNetLayout(
            pixel_count=pixel_count,
            universe=universe,
            packet_size=packet_size,
            even_packet_size=even_packet_size,
            dmx_start_address=dmx_start_address,
            pixels_per_device=pixels_per_device,
            pre_amble=pre_amble,
            post_amble=post_amble,
            rgb_order=rgb_order,
            white_mode=white_mode,
        )
        self._use(
            layout,
            SharedArtNetSender(
                destination=destination, port=port, broadcast=broadcast, sync=sync
            ),
        )

    def _use(self, layout: ArtNetLayout, sender: SharedArtNetSender) -> None:
        self.channel_count = layout.pixel_count * 3
        self._layout = layout
        self._sender = sender
        self._engine = sender._engine
        self._part = sender.add(layout)._native

    @classmethod
    def _test_sender(
        cls,
        *,
        destination: str | IPv4Address | IPv6Address,
        port: int,
        universe: int,
        packet_size: int,
        even_packet_size: bool,
        dmx_start_address: int,
        pixel_count: int,
        pixels_per_device: int,
        pre_amble: bytes,
        post_amble: bytes,
        rgb_order: str,
        white_mode: str,
        broadcast: bool,
        sync: bool = False,
        mode: str,
        backend: str = "batched",
        batch_size: int = 64,
        override_destination: SocketDestination | None = None,
    ) -> Self:
        s = cls.__new__(cls)
        s._use(
            ArtNetLayout(
                pixel_count=pixel_count,
                universe=universe,
                packet_size=packet_size,
                even_packet_size=even_packet_size,
                dmx_start_address=dmx_start_address,
                pixels_per_device=pixels_per_device,
                pre_amble=pre_amble,
                post_amble=post_amble,
                rgb_order=rgb_order,
                white_mode=white_mode,
            ),
            SharedArtNetSender._test_sender(
                destination=destination,
                port=port,
                broadcast=broadcast,
                sync=sync,
                mode=mode,
                backend=backend,
                batch_size=batch_size,
                override_destination=override_destination,
            ),
        )
        return s

    def send(self, frame: Frame) -> None:
        """Send one frame.

        Raises ConnectionRefusedError when the receiver's port is closed, and
        OSError with errno EHOSTUNREACH or ENETUNREACH when its host or network
        cannot be reached. The frame is then not, or not completely, sent. The OS
        may notice only on a later send, so one that succeeds does not prove that the
        receiver is there, and the first after it is back can still raise. A
        broadcast sender reports neither.
        """
        if not self._part.send_common(frame):
            self._part.send(*_normalized(frame, self._layout))

    def close(self, blackout: bool = True) -> None:
        """Wait for any in-flight frame, then use a separate 200ms blackout budget.

        All configured payload slots are cleared, including ambles and padding.
        Cleanup errors are logged; transport closes even after partial blackout.
        """
        self._sender.close(blackout)

    @property
    def closed(self) -> bool:
        return self._engine.closed
