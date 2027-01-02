"""Synchronous E1.31 sender backed by owned native packet storage."""

import logging
import socket
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from ipaddress import IPv4Address, IPv6Address, ip_address
from typing import Self, TypeAlias
from uuid import UUID, uuid4

from led_protocols import _native as _e131
from led_protocols import e131_packet
from led_protocols._destination import SocketDestination
from led_protocols._layout import _Layout
from led_protocols._sender import _whole_frame
from led_protocols._validation import _integer
from led_protocols.e131_packet import DEFAULT_PORT
from led_protocols.frames import Frame
from led_protocols.sharing import (
    Part,
    RawUniverse,
    UniverseLayout,
    UniverseSettingsDiffer,
    check_can_share,
    shared_universes,
)

__all__ = [
    "E131Destinations",
    "E131Layout",
    "E131Sender",
    "SharedE131Sender",
]

_LOGGER = logging.getLogger(__name__)

_Part: TypeAlias = Part[_e131.EnginePart]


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


@dataclass(frozen=True)
class E131Destinations:
    """Where an E131Sender sends its universes.

    Build one with unicast(), for one receiver, broadcast(), for every host of a
    network, or multicast(), for each universe's own group. receiver is None for
    multicast, and is_broadcast says that receiver is a broadcast address.
    """

    receiver: tuple[IPv4Address | IPv6Address, int] | None
    is_broadcast: bool = False

    def __post_init__(self) -> None:
        if self.receiver is None:
            if self.is_broadcast:
                raise ValueError("a broadcast needs its address")
            return
        address, port = self.receiver
        _integer(port, "port", 1, 65535)
        if address.is_multicast:
            raise ValueError(
                f"{address} is a multicast group: use E131Sender.multicast()"
            )
        if address.version == 6:
            raise ValueError(
                "IPv6 destinations are not supported: the UDP transport sends"
                " over IPv4 only"
            )

    @classmethod
    def unicast(
        cls, destination: str | IPv4Address | IPv6Address, port: int = DEFAULT_PORT
    ) -> Self:
        """Every universe to one receiver; a string is looked up as a host name."""
        if destination == "multicast":
            raise ValueError('"multicast" is not a host: use E131Sender.multicast()')
        address = (
            destination
            if isinstance(destination, (IPv4Address, IPv6Address))
            else ip_address(socket.gethostbyname(destination))
        )
        return cls((address, port))

    @classmethod
    def broadcast(
        cls, destination: str | IPv4Address, port: int = DEFAULT_PORT
    ) -> Self:
        """Every universe to a broadcast address, such as 192.0.2.255."""
        return cls((IPv4Address(destination), port), is_broadcast=True)

    @classmethod
    def multicast(cls) -> Self:
        """Each universe to its own group, 239.255.<high byte>.<low byte>."""
        return cls(None)

    def for_universes(self, universes: tuple[int, ...]) -> list[SocketDestination]:
        """The socket address each universe's data packets go to, in order."""
        if self.receiver is None:
            return [(e131_packet.multicast_address(u), DEFAULT_PORT) for u in universes]
        return [self.receiver] * len(universes)


def _socket_engine(destinations: E131Destinations, sync: bytes) -> _e131.Engine:
    return _e131.Engine(destinations.receiver, sync, destinations.is_broadcast)


def _log_cleanup_error(error: str | None) -> None:
    if error:
        _LOGGER.warning("E1.31 cleanup failed: %s", error)


class SharedE131Sender:
    """One E1.31 source for several lights, which can share universes.

    add() gives each light a part of its own to fill. send() then sends all of them as
    one picture, with one packet for each universe. Lights come and go, and the source
    keeps its CID and its sequence numbers.

    sync_universe is that of E131Sender.
    """

    def __init__(
        self,
        destinations: E131Destinations,
        *,
        source_name: str,
        cid: UUID | None = None,
        sync_universe: int | None = None,
        clock: Callable[[], float] = time.monotonic,
        _open_engine: Callable[
            [E131Destinations, bytes], _e131.Engine
        ] = _socket_engine,
    ) -> None:
        if not isinstance(destinations, E131Destinations):
            raise TypeError(
                "destinations must be E131Destinations: use E131Sender.unicast()"
                " or E131Sender.multicast()"
            )
        self._destinations = destinations
        self._source_name = source_name
        self._cid = (cid or uuid4()).bytes
        # 0 in a data packet tells the receivers not to wait for a sync packet.
        self._sync_universe = 0 if sync_universe is None else sync_universe
        self._clock = clock
        # For adding and removing. The engine has a lock of its own.
        self._lock = threading.Lock()
        # The layout and the priority of each light.
        self._lights: dict[_e131.EnginePart, tuple[UniverseLayout, int]] = {}
        sync = (
            b""
            if sync_universe is None
            else bytes(
                e131_packet.sync_template(cid=self._cid, sync_universe=sync_universe)
            )
        )
        self._engine = _open_engine(destinations, sync)

    @classmethod
    def _test_sender(
        cls,
        destinations: E131Destinations,
        *,
        source_name: str,
        mode: str,
        backend: str = "batched",
        batch_size: int = 64,
        override_destination: SocketDestination | None = None,
        cid: UUID | None = None,
        sync_universe: int | None = None,
        clock: Callable[[], float] = time.monotonic,
    ) -> Self:
        def open_test_engine(
            destinations: E131Destinations, sync: bytes
        ) -> _e131.Engine:
            return _e131.Engine._test_engine(
                destinations.receiver,
                sync,
                destinations.is_broadcast,
                mode,
                backend,
                batch_size,
                override_destination,
            )

        return cls(
            destinations,
            source_name=source_name,
            cid=cid,
            sync_universe=sync_universe,
            clock=clock,
            _open_engine=open_test_engine,
        )

    def add(self, layout: E131Layout, *, priority: int = 100) -> _Part:
        """Add a light. It shows nothing before its first frame.

        Raises ChannelsTaken if another light has some of its channels, and
        UniverseSettingsDiffer if one has a universe with another priority.
        """
        return self._add(layout, layout, priority, _normalizer(layout))

    def add_universe(
        self, universe: int, size: int = 512, *, priority: int = 100
    ) -> _Part:
        """Add a whole universe, for lights whose channels the program sets itself.

        Its frames have size levels, one for each channel from 1 on, which go out as they
        are. Raises what add() raises.
        """
        _integer(universe, "universe", 1, 63999)
        _integer(size, "size", 1, 512)
        raw = RawUniverse(universe, size)
        return self._add(
            raw, None, priority, lambda frame: _whole_frame(frame, size, 1, rows=False)
        )

    def _add(
        self,
        place: UniverseLayout,
        layout: E131Layout | None,
        priority: int,
        normalized: Callable[[Frame], Frame],
    ) -> _Part:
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
            destinations = self._destinations.for_universes(universes)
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
        return Part(place, native, normalized, self._remove)

    def _discovery(self, *added: UniverseLayout) -> list[bytes]:
        """The packets that announce the universes of all lights."""
        layouts = [*(layout for layout, _ in self._lights.values()), *added]
        universes = {u for layout in layouts for u in layout.universes}
        return list(
            e131_packet.discovery_packets(
                tuple(universes), cid=self._cid, source_name=self._source_name
            )
        )

    def _remove(self, native: _e131.EnginePart) -> None:
        with self._lock:
            if self._lights.pop(native, None) is not None:
                _log_cleanup_error(native.remove(self._discovery()))

    def send(self) -> None:
        """Send one picture of all lights. One without a new frame shows its last.

        Raises what E131Sender.send() raises for a receiver that is gone.
        """
        self._engine.send(self._clock())

    def service(self, now: float | None = None) -> None:
        """Send discovery, and the last picture again when it is due.

        See E131Sender.service().
        """
        self._engine.service(self._clock() if now is None else now)

    def close(self, blackout: bool = True) -> None:
        """Turn all lights dark, end the streams, and close the socket."""
        if not self.closed:
            self._engine.close(blackout, self._clock())
            _log_cleanup_error(self._engine.cleanup_error())

    @property
    def closed(self) -> bool:
        return self._engine.closed


class E131Sender:
    """E1.31 output to one receiver, a broadcast address, or multicast groups.

    E131Sender.unicast(), E131Sender.broadcast() and E131Sender.multicast()
    build the destinations and the sender together. For several lights in the same
    universes there is SharedE131Sender.

    sync_universe: with a universe here, such as 63999, a sync packet follows each frame,
    and receivers that know it show all universes at once. They may stop showing new
    frames while only the sync packets get lost. None, the default, sends none, and a
    receiver shows each universe as it comes.
    """

    def __init__(
        self,
        layout: E131Layout,
        destinations: E131Destinations,
        *,
        source_name: str,
        priority: int = 100,
        cid: UUID | None = None,
        sync_universe: int | None = None,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._use(
            layout,
            priority,
            SharedE131Sender(
                destinations,
                source_name=source_name,
                cid=cid,
                sync_universe=sync_universe,
                clock=clock,
            ),
        )

    def _use(self, layout: E131Layout, priority: int, sender: SharedE131Sender) -> None:
        self.layout = layout
        self._sender = sender
        self._engine = sender._engine
        self._part = sender.add(layout, priority=priority)._native
        self._normalized = _normalizer(layout)

    @classmethod
    def unicast(
        cls,
        layout: E131Layout,
        destination: str | IPv4Address | IPv6Address,
        *,
        source_name: str,
        port: int = DEFAULT_PORT,
        priority: int = 100,
        cid: UUID | None = None,
        sync_universe: int | None = None,
        clock: Callable[[], float] = time.monotonic,
    ) -> Self:
        """Send every universe to one receiver. See E131Destinations.unicast()."""
        return cls(
            layout,
            E131Destinations.unicast(destination, port),
            source_name=source_name,
            priority=priority,
            cid=cid,
            sync_universe=sync_universe,
            clock=clock,
        )

    @classmethod
    def broadcast(
        cls,
        layout: E131Layout,
        destination: str | IPv4Address,
        *,
        source_name: str,
        port: int = DEFAULT_PORT,
        priority: int = 100,
        cid: UUID | None = None,
        sync_universe: int | None = None,
        clock: Callable[[], float] = time.monotonic,
    ) -> Self:
        """Send every universe to a broadcast address, such as 192.0.2.255."""
        return cls(
            layout,
            E131Destinations.broadcast(destination, port),
            source_name=source_name,
            priority=priority,
            cid=cid,
            sync_universe=sync_universe,
            clock=clock,
        )

    @classmethod
    def multicast(
        cls,
        layout: E131Layout,
        *,
        source_name: str,
        priority: int = 100,
        cid: UUID | None = None,
        sync_universe: int | None = None,
        clock: Callable[[], float] = time.monotonic,
    ) -> Self:
        """Send each universe to its own group, 239.255.<high byte>.<low byte>."""
        return cls(
            layout,
            E131Destinations.multicast(),
            source_name=source_name,
            priority=priority,
            cid=cid,
            sync_universe=sync_universe,
            clock=clock,
        )

    @classmethod
    def _test_sender(
        cls,
        layout: E131Layout,
        destinations: E131Destinations,
        *,
        source_name: str,
        mode: str,
        backend: str = "batched",
        batch_size: int = 64,
        override_destination: SocketDestination | None = None,
        priority: int = 100,
        cid: UUID | None = None,
        sync_universe: int | None = None,
        clock: Callable[[], float] = time.monotonic,
    ) -> Self:
        sender = cls.__new__(cls)
        sender._use(
            layout,
            priority,
            SharedE131Sender._test_sender(
                destinations,
                source_name=source_name,
                mode=mode,
                backend=backend,
                batch_size=batch_size,
                override_destination=override_destination,
                cid=cid,
                sync_universe=sync_universe,
                clock=clock,
            ),
        )
        return sender

    def send(self, frame: Frame) -> None:
        """Send one frame, then a sync packet unless sync_universe is None.

        A unicast sender sends the sync to its receiver, a broadcast sender to
        its broadcast address, and a multicast sender to the sync universe's
        group.

        Raises ConnectionRefusedError when the receiver's port is closed, and
        OSError with errno EHOSTUNREACH or ENETUNREACH when its host or network
        cannot be reached. The frame is then not, or not completely, sent. The OS
        may notice only on a later send, so one that succeeds does not prove that the
        receiver is there, and the first after it is back can still raise.
        A broadcast or multicast sender does not notice a receiver that is gone. It
        raises OSError when its own host cannot send the data, except that a multicast
        sync that cannot go out is skipped.
        """
        now = self._sender._clock()
        if not self._part.send_common(frame, now):
            self._part.send(self._normalized(frame), now)

    def service(self, now: float | None = None) -> None:
        """Send discovery, and refresh the last frame when it is due.

        Raises the errors send() raises for the refresh. Discovery, which goes
        to its multicast group whatever the destination, never raises: one
        that cannot go out, as from a host with no multicast route, is skipped
        until the next is due.
        """
        self._sender.service(now)

    def close(self, blackout: bool = True) -> None:
        self._sender.close(blackout)

    @property
    def closed(self) -> bool:
        return self._engine.closed
