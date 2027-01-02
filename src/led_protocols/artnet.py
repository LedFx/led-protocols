"""Art-Net: one light, or several that share universes."""

import threading
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import cast

import numpy as np
from numpy.typing import NDArray

from led_protocols import _native
from led_protocols._destination import socket_destination
from led_protocols._layout import _Layout
from led_protocols._sender import (
    ColorOrder,
    Host,
    Sender,
    WhiteMode,
    _whole_frame,
    _wire,
)
from led_protocols._validation import _a_layout, _clamped, _integer
from led_protocols.frames import Frame
from led_protocols.sharing import (
    Part,
    RawUniverse,
    UniverseLayout,
    _SharedSender,
    check_can_share,
)

DEFAULT_PORT = 6454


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


class SharedArtNetSender(_SharedSender):
    """One Art-Net output for several lights, which can share universes.

    add() gives each light a part of its own to fill. send() then sends all of them as
    one picture, with one packet for each universe. The rest is as with every sender.

    port, broadcast and sync are those of ArtNetSender.
    """

    service_interval: float | None = 1.0
    _engine: _native.ArtNetEngine
    _lights: dict[_native.ArtNetEnginePart, UniverseLayout]

    def __init__(
        self,
        host: Host,
        *,
        port: int = DEFAULT_PORT,
        broadcast: bool = False,
        sync: bool = False,
    ) -> None:
        _integer(port, "port", 1, 65535)
        if type(broadcast) is not bool or type(sync) is not bool:
            raise TypeError("broadcast and sync must be bool")
        self._host = host
        self._lock = threading.Lock()
        self._lights = {}
        wire = _wire.get()
        self._engine = _native.ArtNetEngine(
            socket_destination(host, port),
            broadcast,
            sync,
            wire.mode,
            wire.backend,
            wire.batch_size,
            wire.receiver,
            wire.clock,
        )

    def add(self, layout: ArtNetLayout) -> Part:
        """Add a light. It shows nothing before its first frame.

        The packets of a universe are as long as the largest universe_size in it needs,
        and even if one light wants that. They don't get shorter when a light goes, unless
        it was the last one in the universe.

        Raises ChannelsTaken if another light has some of its channels.
        """
        _a_layout(layout, ArtNetLayout)
        native = self._add(layout, layout)
        return Part(layout, native, _normalizer(layout), lambda: self._remove(native))

    def add_universe(self, universe: int, size: int = 512) -> Part:
        """Add a whole universe, for lights whose channels the program sets itself.

        Its frames have size levels, one for each channel from 1 on, which go out as they
        are. Raises ChannelsTaken if a light has some of these channels.
        """
        _integer(universe, "universe", 0, 32767)
        _integer(size, "size", 1, 512)
        raw = RawUniverse(universe, size)
        native = self._add(raw, None)
        return Part(
            raw,
            native,
            lambda frame: _whole_frame(frame, size, 1, rows=False),
            lambda: self._remove(native),
        )

    def _add(
        self, place: UniverseLayout, layout: ArtNetLayout | None
    ) -> _native.ArtNetEnginePart:
        with self._lock:
            for other in self._lights.values():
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
            self._lights[native] = place
        return native

    def _remove(self, native: _native.ArtNetEnginePart) -> None:
        with self._lock:
            if self._lights.pop(native, None) is not None:
                self._log_unsent(native.remove())


class ArtNetSender(Sender):
    """Art-Net: one ArtDmx packet for each universe of the light.

    universe is the first one, 0 to 32767, and start_channel the light's first channel
    in it, 1 to 512. universe_size is how many channels the light uses in a universe
    before it goes on in the next one: 510 are 170 whole LEDs. With even_packet_size a
    packet with an odd number of channels gets one more, as Art-Net asks for.

    pixels_per_device, pre_amble and post_amble are for a light of several devices in a
    row: the ambles are bytes that stand before and after each group of so many LEDs, or
    before and after all of them with 0. color_order and white_mode are those of
    DDPSender, but white comes out of the levels as given, and only then they become
    bytes.

    broadcast says that host is a broadcast address. With sync, an ArtSync packet
    follows each frame, so that the receiver shows all universes at once. Not every
    receiver knows it.

    For several lights in the same universes there is SharedArtNetSender.
    """

    service_interval: float | None = 1.0
    layout: ArtNetLayout
    _engine: _native.ArtNetEngine

    def __init__(
        self,
        host: Host,
        pixel_count: int,
        *,
        port: int = DEFAULT_PORT,
        universe: int = 0,
        start_channel: int = 1,
        universe_size: int = 510,
        even_packet_size: bool = True,
        pixels_per_device: int = 0,
        pre_amble: bytes = b"",
        post_amble: bytes = b"",
        color_order: ColorOrder = "RGB",
        white_mode: WhiteMode | None = None,
        broadcast: bool = False,
        sync: bool = False,
    ) -> None:
        self.layout = ArtNetLayout(
            pixel_count,
            universe=universe,
            start_channel=start_channel,
            universe_size=universe_size,
            even_packet_size=even_packet_size,
            pixels_per_device=pixels_per_device,
            pre_amble=pre_amble,
            post_amble=post_amble,
            color_order=color_order,
            white_mode=white_mode,
        )
        shared = SharedArtNetSender(host, port=port, broadcast=broadcast, sync=sync)
        self._host = host
        self.pixel_count = pixel_count
        self._engine = shared._engine
        self._part = shared._add(self.layout, self.layout)
        self._normalized = _normalizer(self.layout)

    def send(self, frame: Frame) -> bool:
        """Send one frame. Always True: each frame goes out. See Sender.send()."""
        if not self._part.send_common(frame):
            self._part.send(self._normalized(frame))
        return True
