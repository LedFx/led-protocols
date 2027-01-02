"""Art-Net senders with cached channel layouts and owned UDP transport."""

import logging
import threading
from collections.abc import Callable
from dataclasses import dataclass, field
from ipaddress import IPv4Address, IPv6Address
from typing import Self, TypeAlias, cast

import numpy as np
from numpy.typing import NDArray

from led_protocols import _native
from led_protocols._destination import SocketDestination, socket_destination
from led_protocols._layout import _Layout
from led_protocols._sender import ColorOrder, WhiteMode, _whole_frame
from led_protocols._validation import _clamped, _integer
from led_protocols.frames import Frame
from led_protocols.sharing import Part, RawUniverse, UniverseLayout, check_can_share

_LOGGER = logging.getLogger(__name__)

DEFAULT_PORT = 6454

_Part: TypeAlias = Part[_native.ArtNetEnginePart]


@dataclass(frozen=True)
class ArtNetLayout(_Layout):
    """The channels of one light in Art-Net universes, 0 to 32767.

    pixel_count is the number of LEDs in a frame, and start_channel counts from 1. The
    other settings are those of ArtNetSender.

    even_packet_size: whether a packet with an odd number of channels gets one more, as
    Art-Net asks for. Lights in the same universe can have another universe_size and
    even_packet_size: see SharedArtNetSender.add().
    """

    _universes = range(32768)

    even_packet_size: bool = field(default=True, kw_only=True)

    def __post_init__(self) -> None:
        super().__post_init__()
        if type(self.even_packet_size) is not bool:
            raise TypeError("even_packet_size must be bool")


def _normalizer(layout: ArtNetLayout) -> Callable[[Frame], Frame]:
    """Makes a frame what the native engine takes."""

    def normalized(frame: Frame) -> Frame:
        if (
            layout.white_mode == "accurate"
            and isinstance(frame, np.ndarray)
            and frame.dtype.kind in "uif"
            and not (frame.dtype.isnative and frame.dtype.char in "Bfd")
            and frame.shape == (layout.pixel_count, 3)
        ):
            return _less_white(cast(NDArray[np.number], frame), layout.color_order)
        return _whole_frame(frame, layout.pixel_count, layout._levels_each, rows=True)

    return normalized


def _less_white(frame: NDArray[np.number], order: ColorOrder) -> NDArray[np.uint8]:
    """Levels of a rare type as they go out. White comes out of them in that type."""
    rgb = frame[:, ["RGB".index(color) for color in order]]
    white = rgb.min(axis=1, keepdims=True)
    # Without a sign, as the difference of two integers may not fit their type.
    wide = (rgb, white)
    if frame.dtype.kind == "i":
        wide = (rgb.astype(np.uint64), white.astype(np.uint64))
    with np.errstate(over="ignore", invalid="ignore"):
        rest = wide[0] - wide[1]
    # Infinite light is all white, and infinity less infinity would be NaN.
    colors = _clamped(np.where(rgb == white, 0, rest))
    return np.concatenate([colors, _clamped(white)], axis=1)


def _log_cleanup_error(error: str | None) -> None:
    if error:
        _LOGGER.warning("Art-Net cleanup failed: %s", error)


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
        self._layouts: dict[_native.ArtNetEnginePart, UniverseLayout] = {}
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

    def add(self, layout: ArtNetLayout) -> _Part:
        """Add a light. It shows nothing before its first frame.

        The packets of a universe are as long as the largest universe_size in it needs,
        and even if one light wants that. They don't get shorter when a light goes, unless
        it was the last one in the universe.

        Raises ChannelsTaken if another light has some of its channels.
        """
        return self._add(layout, layout, _normalizer(layout))

    def add_universe(self, universe: int, size: int = 512) -> _Part:
        """Add a whole universe, for lights whose channels the program sets itself.

        Its frames have size levels, one for each channel from 1 on, which go out as they
        are. Raises ChannelsTaken if a light has some of these channels.
        """
        _integer(universe, "universe", 0, 32767)
        _integer(size, "size", 1, 512)
        raw = RawUniverse(universe, size)
        return self._add(
            raw, None, lambda frame: _whole_frame(frame, size, 1, rows=False)
        )

    def _add(
        self,
        place: UniverseLayout,
        layout: ArtNetLayout | None,
        normalized: Callable[[Frame], Frame],
    ) -> _Part:
        with self._lock:
            for other in self._layouts.values():
                check_can_share(place, other)
            if layout is None:
                size = len(place.channel_positions)
                native = self._engine.add(size, False, place.universes[0], size)
            else:
                native = self._engine.add(
                    layout.pixel_count * layout._levels_each,
                    True,
                    layout.universe,
                    layout.universe_size,
                    layout.even_packet_size,
                    layout.start_channel,
                    min(layout.pixels_per_device, layout.pixel_count),
                    layout.pre_amble,
                    layout.post_amble,
                    layout.color_order,
                    layout.white_mode,
                )
            self._layouts[native] = place
        return Part(place, native, normalized, self._remove)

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

    Logical universe_size is independent of wire padding. Odd lengths with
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
        universe_size: int,
        even_packet_size: bool,
        start_channel: int,
        pixel_count: int,
        pixels_per_device: int,
        pre_amble: bytes,
        post_amble: bytes,
        color_order: ColorOrder,
        white_mode: WhiteMode | None,
        broadcast: bool,
        sync: bool = False,
    ) -> None:
        layout = ArtNetLayout(
            pixel_count=pixel_count,
            universe=universe,
            universe_size=universe_size,
            even_packet_size=even_packet_size,
            start_channel=start_channel,
            pixels_per_device=pixels_per_device,
            pre_amble=pre_amble,
            post_amble=post_amble,
            color_order=color_order,
            white_mode=white_mode,
        )
        self._use(
            layout,
            SharedArtNetSender(
                destination=destination, port=port, broadcast=broadcast, sync=sync
            ),
        )

    def _use(self, layout: ArtNetLayout, sender: SharedArtNetSender) -> None:
        self.channel_count = layout.pixel_count * layout._levels_each
        self._sender = sender
        self._engine = sender._engine
        self._part = sender.add(layout)._native
        self._normalized = _normalizer(layout)

    @classmethod
    def _test_sender(
        cls,
        *,
        destination: str | IPv4Address | IPv6Address,
        port: int,
        universe: int,
        universe_size: int,
        even_packet_size: bool,
        start_channel: int,
        pixel_count: int,
        pixels_per_device: int,
        pre_amble: bytes,
        post_amble: bytes,
        color_order: ColorOrder,
        white_mode: WhiteMode | None,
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
                universe_size=universe_size,
                even_packet_size=even_packet_size,
                start_channel=start_channel,
                pixels_per_device=pixels_per_device,
                pre_amble=pre_amble,
                post_amble=post_amble,
                color_order=color_order,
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
            self._part.send(self._normalized(frame))

    def close(self, blackout: bool = True) -> None:
        """Wait for any in-flight frame, then use a separate 200ms blackout budget.

        All configured payload slots are cleared, including ambles and padding.
        Cleanup errors are logged; transport closes even after partial blackout.
        """
        self._sender.close(blackout)

    @property
    def closed(self) -> bool:
        return self._engine.closed
