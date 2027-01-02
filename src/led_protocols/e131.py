"""E1.31, also called sACN: one light, or several that share universes."""

import threading
from collections.abc import Callable
from dataclasses import dataclass, field
from ipaddress import IPv4Address
from typing import Self
from uuid import UUID, uuid4

from led_protocols import _native as _e131
from led_protocols import e131_packet
from led_protocols._destination import address_of
from led_protocols._layout import _Layout
from led_protocols._sender import (
    ColorOrder,
    Host,
    Sender,
    WhiteMode,
    _whole_frame,
    _wire,
)
from led_protocols._validation import _a_layout, _integer
from led_protocols.e131_packet import DEFAULT_PORT
from led_protocols.frames import Frame
from led_protocols.sharing import (
    Part,
    RawUniverse,
    UniverseLayout,
    UniverseSettingsDiffer,
    _SharedSender,
    check_can_share,
    shared_universes,
)

__all__ = [
    "E131Layout",
    "E131Sender",
    "SharedE131Sender",
]

SOURCE_NAME = "led-protocols"


@dataclass(frozen=True)
class E131Layout(_Layout):
    """The channels of one light in sACN universes, 1 to 63999.

    pixel_count is the number of LEDs in a frame, and start_channel counts from 1. It can
    be beyond the first universe. The other settings are those of ArtNetLayout.
    """

    _universes = range(1, 64000)
    _last_start = 2**31

    universe: int = field(default=1, kw_only=True)


def _normalizer(layout: E131Layout) -> Callable[[Frame], Frame]:
    """Makes a frame what the native engine takes."""
    return lambda frame: _whole_frame(
        frame, layout.pixel_count, layout._levels_each, rows=False
    )


def _receiver(
    host: Host, port: int, broadcast: bool, name: str
) -> tuple[IPv4Address, int]:
    """Where a sender with this class name sends, if it isn't made with multicast()."""
    _integer(port, "port", 1, 65535)
    if type(broadcast) is not bool:
        raise TypeError("broadcast must be bool")
    if host == "multicast":
        raise ValueError(f'"multicast" is not a host: use {name}.multicast()')
    address = address_of(host)
    if address.is_multicast:
        raise ValueError(f"{address} is a multicast group: use {name}.multicast()")
    if not isinstance(address, IPv4Address):
        raise ValueError(  # noqa: TRY004 - another address would do
            "IPv6 destinations are not supported: E1.31 is sent over IPv4 only"
        )
    return (address, port)


class SharedE131Sender(_SharedSender):
    """One E1.31 source for several lights, which can share universes.

    add() gives each light a part of its own to fill. send() then sends all of them as
    one picture, with one packet for each universe. Lights come and go, and the source
    keeps its CID and its sequence numbers. The rest is as with every sender.

    SharedE131Sender.multicast() sends each universe to its own multicast group. The
    settings are those of E131Sender.
    """

    service_interval: float | None = 0.5
    _engine: _e131.Engine
    # The layout and the priority of each light.
    _lights: dict[_e131.EnginePart, tuple[UniverseLayout, int]]

    def __init__(
        self,
        host: Host,
        *,
        port: int = DEFAULT_PORT,
        broadcast: bool = False,
        source_name: str = SOURCE_NAME,
        cid: UUID | None = None,
        sync_universe: int | None = None,
    ) -> None:
        receiver = _receiver(host, port, broadcast, type(self).__name__)
        self._host = host
        self._open(receiver, broadcast, source_name, cid, sync_universe)

    @classmethod
    def multicast(
        cls,
        *,
        source_name: str = SOURCE_NAME,
        cid: UUID | None = None,
        sync_universe: int | None = None,
    ) -> Self:
        """Send each universe to its own group, 239.255.<high byte>.<low byte>."""
        sender = object.__new__(cls)
        sender._host = None
        sender._open(None, False, source_name, cid, sync_universe)
        return sender

    def _open(
        self,
        receiver: tuple[IPv4Address, int] | None,
        broadcast: bool,
        source_name: str,
        cid: UUID | None,
        sync_universe: int | None,
    ) -> None:
        if cid is not None and not isinstance(cid, UUID):
            raise TypeError("cid must be a uuid.UUID")
        self._receiver = receiver
        self._source_name = source_name
        self._cid = (cid or uuid4()).bytes
        # 0 in a data packet tells the receivers not to wait for a sync packet.
        self._sync_universe = 0 if sync_universe is None else sync_universe
        self._lock = threading.Lock()
        self._lights = {}
        sync = (
            b""
            if sync_universe is None
            else bytes(
                e131_packet.sync_template(cid=self._cid, sync_universe=sync_universe)
            )
        )
        wire = _wire.get()
        self._engine = _e131.Engine(
            receiver,
            sync,
            broadcast,
            wire.mode,
            wire.backend,
            wire.batch_size,
            wire.receiver,
            wire.clock,
        )

    def add(self, layout: E131Layout, *, priority: int = 100) -> Part:
        """Add a light. It shows nothing before its first frame.

        Raises ChannelsTaken if another light has some of its channels, and
        UniverseSettingsDiffer if one has a universe with another priority.
        """
        _a_layout(layout, E131Layout)
        native = self._add(layout, layout, priority)
        return Part(layout, native, _normalizer(layout), lambda: self._remove(native))

    def add_universe(
        self, universe: int, size: int = 512, *, priority: int = 100
    ) -> Part:
        """Add a whole universe, for lights whose channels the program sets itself.

        Its frames have size levels, one for each channel from 1 on, which go out as they
        are. Raises what add() raises.
        """
        _integer(universe, "universe", 1, 63999)
        _integer(size, "size", 1, 512)
        raw = RawUniverse(universe, size)
        native = self._add(raw, None, priority)
        return Part(
            raw,
            native,
            lambda frame: _whole_frame(frame, size, 1, rows=False),
            lambda: self._remove(native),
        )

    def _add(
        self, place: UniverseLayout, layout: E131Layout | None, priority: int
    ) -> _e131.EnginePart:
        universes = place.universes
        templates = [
            bytes(
                e131_packet.data_template(
                    universe,
                    cid=self._cid,
                    source_name=self._source_name,
                    priority=priority,
                    sync_universe=self._sync_universe,
                )
            )
            for universe in universes
        ]
        with self._lock:
            for other, its_priority in self._lights.values():
                check_can_share(place, other)
                shared = shared_universes(place, other)
                if shared and priority != its_priority:
                    raise UniverseSettingsDiffer(other, shared[0])
            destinations = [
                self._receiver or (e131_packet.multicast_address(u), DEFAULT_PORT)
                for u in universes
            ]
            discovery = self._discovery(place)
            if layout is None:
                size = len(place.channel_positions)
                native = self._engine.add(
                    universes[0], templates, destinations, discovery, size
                )
            else:
                native = self._engine.add(
                    universes[0],
                    templates,
                    destinations,
                    discovery,
                    layout.pixel_count * layout._levels_each,
                    layout.universe_size,
                    layout.start_channel,
                    min(layout.pixels_per_device, layout.pixel_count),
                    layout.pre_amble,
                    layout.post_amble,
                    layout.color_order,
                    layout.white_mode,
                )
            self._lights[native] = place, priority
        return native

    def _discovery(self, *added: UniverseLayout) -> list[bytes]:
        """The packets that announce the universes of all lights, and of the sync."""
        layouts = [*(layout for layout, _ in self._lights.values()), *added]
        universes = {u for layout in layouts for u in layout.universes}
        if self._sync_universe:
            universes.add(self._sync_universe)
        return list(
            e131_packet.discovery_packets(
                tuple(universes), cid=self._cid, source_name=self._source_name
            )
        )

    def _remove(self, native: _e131.EnginePart) -> None:
        with self._lock:
            if self._lights.pop(native, None) is not None:
                self._log_unsent(native.remove(self._discovery()))


class E131Sender(Sender):
    """E1.31, which is streaming ACN: one packet for each universe of the light.

    host is the light, or with broadcast=True a broadcast address.
    E131Sender.multicast() sends each universe to its own multicast group.

    universe is the first one, 1 to 63999, and start_channel the light's first channel
    in it, which can be beyond its end. The other settings of the channels are those of
    ArtNetSender, and color_order and white_mode those of DDPSender.

    source_name tells people who sends, in at most 63 bytes. If two sources send the
    same universe, receivers show the one with the higher priority, 0 to 200. cid is the
    source's own ID, a random one if there is none.

    sync_universe: with a universe here, such as 63999, a sync packet follows each frame,
    and receivers that know it show all universes at once. They may stop showing new
    frames while only the sync packets get lost. None sends none, and a receiver shows
    each universe as it comes.

    Without a frame for 2.5 seconds receivers drop the source. service() also announces
    the universes, every 10 seconds. close() ends the streams, and then it is up to the
    receiver what the light shows.

    For several lights in the same universes there is SharedE131Sender.
    """

    service_interval: float | None = 0.5
    layout: E131Layout
    _engine: _e131.Engine

    def __init__(
        self,
        host: Host,
        pixel_count: int,
        *,
        port: int = DEFAULT_PORT,
        universe: int = 1,
        start_channel: int = 1,
        universe_size: int = 510,
        pixels_per_device: int = 0,
        pre_amble: bytes = b"",
        post_amble: bytes = b"",
        color_order: ColorOrder = "RGB",
        white_mode: WhiteMode | None = None,
        broadcast: bool = False,
        source_name: str = SOURCE_NAME,
        priority: int = 100,
        cid: UUID | None = None,
        sync_universe: int | None = None,
    ) -> None:
        layout = E131Layout(
            pixel_count,
            universe=universe,
            start_channel=start_channel,
            universe_size=universe_size,
            pixels_per_device=pixels_per_device,
            pre_amble=pre_amble,
            post_amble=post_amble,
            color_order=color_order,
            white_mode=white_mode,
        )
        # With the name of this class in its errors.
        address, _ = _receiver(host, port, broadcast, type(self).__name__)
        shared = SharedE131Sender(
            address,
            port=port,
            broadcast=broadcast,
            source_name=source_name,
            cid=cid,
            sync_universe=sync_universe,
        )
        self._host = host
        self._use(shared, layout, priority)

    @classmethod
    def multicast(
        cls,
        pixel_count: int,
        *,
        universe: int = 1,
        start_channel: int = 1,
        universe_size: int = 510,
        pixels_per_device: int = 0,
        pre_amble: bytes = b"",
        post_amble: bytes = b"",
        color_order: ColorOrder = "RGB",
        white_mode: WhiteMode | None = None,
        source_name: str = SOURCE_NAME,
        priority: int = 100,
        cid: UUID | None = None,
        sync_universe: int | None = None,
    ) -> Self:
        """Send each universe to its own group, 239.255.<high byte>.<low byte>."""
        layout = E131Layout(
            pixel_count,
            universe=universe,
            start_channel=start_channel,
            universe_size=universe_size,
            pixels_per_device=pixels_per_device,
            pre_amble=pre_amble,
            post_amble=post_amble,
            color_order=color_order,
            white_mode=white_mode,
        )
        sender = object.__new__(cls)
        sender._host = None
        shared = SharedE131Sender.multicast(
            source_name=source_name, cid=cid, sync_universe=sync_universe
        )
        sender._use(shared, layout, priority)
        return sender

    def _use(self, shared: SharedE131Sender, layout: E131Layout, priority: int) -> None:
        self.layout = layout
        self.pixel_count = layout.pixel_count
        self._engine = shared._engine
        self._part = shared._add(layout, layout, priority)
        self._normalized = _normalizer(layout)

    def send(self, frame: Frame) -> bool:
        """Send one frame. False if it was left out as unchanged. See Sender.send().

        As the standard asks, the same picture goes out three times, and then again 0.8
        seconds after the last packet. What counts are the bytes that would go out.
        After an error every frame counts as new.

        With broadcast or multicast nobody tells that a receiver is gone. A multicast
        sync packet that can't go out is skipped.
        """
        sent = self._part.send_common(frame)
        if sent is None:
            sent = self._part.send(self._normalized(frame))
        return sent
