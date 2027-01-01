"""A DMX node for LEDs that waits for ArtSync and for the sync of sACN (E1.31).

A port of lib-artnet/src/node/artnetnode.cpp and lib-e131/src/node/e131bridge.cpp of
rpidmx512. Copyright (c) 2016-2026 Arjan van Vught, MIT license. Each method names the
function that it follows.
"""

from dataclasses import dataclass, field

SLOTS = 512
# What stands behind a packet that is too short. In the node it is anything.
BEHIND = bytes(66000)


@dataclass
class Source:
    """Who sends to a port. Without an address there is nobody."""

    address: int = 0
    name: bytes | int = b""
    sequence: int = 0
    seen: int = 0
    slots: bytes = bytes(SLOTS)


@dataclass
class Port:
    """One universe: the levels of two sources at most, and what its LEDs show."""

    universe: int
    a: Source = field(default_factory=Source)
    b: Source = field(default_factory=Source)
    merging: bool = False
    pending: bool = False
    sends: bool = False
    held: bytes = bytes(SLOTS)
    shown: bytes = bytes(SLOTS)

    def take(self, source: Source, levels: bytes, merge: bool) -> None:
        """dmxnode::Data and DmxNodeOutputType::SetData(): the higher level wins."""
        source.slots = levels + source.slots[len(levels) :]
        if merge:
            levels = bytes(map(max, self.a.slots, self.b.slots))[: len(levels)]
        self.held = levels + self.held[len(levels) :]


class Node:
    """What both protocols share: universes one after the other, full of LEDs."""

    def __init__(self, leds: int, *, universe: int = 1, channels: int = 3) -> None:
        self.refused: list[str] = []
        self._channels = channels
        self._count = leds
        in_one = SLOTS // channels
        ports = range(universe, universe + (leds + in_one - 1) // in_one)
        self._ports = [Port(number) for number in ports]
        self._now = 10000
        self._last_packet = 0
        self._merge_mode = False

    @property
    def leds(self) -> list[tuple[int, ...]]:
        size = self._channels
        lit = [
            tuple(port.shown[at : at + size])
            for port in self._ports
            for at in range(0, SLOTS - size + 1, size)
        ]
        return lit[: self._count]

    @property
    def slots(self) -> list[bytes]:
        """What each universe shows."""
        return [port.shown for port in self._ports]

    def _refuse(self, why: str) -> None:
        self.refused.append(why)

    def _show(self, port: Port, now: bool) -> None:
        if now:
            port.shown = port.held
            port.sends = True
        else:
            port.pending = True

    def _sync(self) -> None:
        for port in self._ports:
            if port.pending:
                port.shown = port.held
                port.pending = False
                port.sends = True

    def _check_merge_timeouts(self, port: Port) -> None:
        for source in (port.a, port.b):
            if self._now - source.seen > 10000:
                source.address = 0
                port.merging = False
        if not any(each.merging for each in self._ports):
            self._merge_mode = False

    def _merge(self, port: Port) -> None:
        self._merge_mode = port.merging = True


class ArtNetNode(Node):
    """ArtNetNode"""

    def __init__(self, leds: int, *, universe: int = 1, channels: int = 3) -> None:
        super().__init__(leds, universe=universe, channels=channels)
        self._synchronous = False
        self._last_sync = 0
        self._last_sender = 0

    def receive(self, data: bytes) -> None:
        self.receive_from(1, data)

    def receive_from(self, address: int, data: bytes) -> None:
        """InputUdp()"""
        memory = data + BEHIND
        if len(data) < 12 or memory[:8] != b"Art-Net\0" or memory[10:12] != b"\0\x0e":
            return self._refuse("not Art-Net 4 in protocol version 14")
        self._last_packet = self._now
        if self._synchronous and self._now - self._last_sync >= 4000:
            self._synchronous = False
        opcode = int.from_bytes(memory[8:10], "little")
        if opcode == 0x5000:
            self._handle_dmx(address, memory)
            self._last_sender = address
        elif opcode != 0x5200:
            self._refuse(f"opcode {opcode:#06x}")
        elif self._last_sender != address or self._merge_mode:
            self._refuse("ArtSync from another sender than the levels")
        else:
            # HandleSync(): the first one only says that from now on it has to wait.
            self._last_sync = self._now
            if self._synchronous:
                self._sync()
            self._synchronous = True
        return None

    def wait(self, seconds: float) -> None:
        """Run()"""
        self._now += round(seconds * 1000)
        if self._now - self._last_packet >= 10000:
            self._merge_mode = self._synchronous = False
            for port in self._ports:
                port.a.address = port.b.address = 0

    def _handle_dmx(self, address: int, memory: bytes) -> None:
        """HandleDmx()"""
        physical = memory[13]
        universe = int.from_bytes(memory[14:16], "little")
        length = min(int.from_bytes(memory[16:18], "big"), SLOTS)
        for port in self._ports:
            if port.universe != universe:
                continue
            if self._merge_mode:
                self._check_merge_timeouts(port)
            source = self._source(port, address, physical)
            if source is None:
                return self._refuse("more than two sources")
            source.address, source.name, source.seen = address, physical, self._now
            merge = bool(port.a.address and port.b.address)
            if merge:
                self._merge(port)
            port.take(source, memory[18 : 18 + length], merge)
            self._show(port, not self._synchronous or port.merging)
        if universe not in [port.universe for port in self._ports]:
            self._refuse(f"universe {universe} isn't one of its own")
        return None

    def _source(self, port: Port, address: int, physical: int) -> Source | None:
        """The nine cases of HandleDmx()"""
        a, b = port.a, port.b
        if not a.address and not b.address:
            return a
        for source in (a, b):
            if (source.address, source.name) == (address, physical):
                return source
        for old, new in ((a, b), (b, a)):
            if not new.address and (old.address != address or new.name != physical):
                return new
        return None


class SacnNode(Node):
    """E131Bridge"""

    def __init__(self, leds: int, *, universe: int = 1, channels: int = 3) -> None:
        super().__init__(leds, universe=universe, channels=channels)
        self._priority = 1
        self._sync_addresses = [0, 0]
        self._synchronized = False
        self._forced = False
        self._last_sync = 0
        self._data_loss = False

    @property
    def has_source(self) -> bool:
        """Whether somebody still sends the levels that it shows."""
        return any(port.a.address or port.b.address for port in self._ports)

    def receive(self, data: bytes) -> None:
        self.receive_from(1, data)

    def receive_from(self, address: int, data: bytes) -> None:
        """InputUdp(), IsValidRoot() and IsValidDataPacket()"""
        memory = data + BEHIND
        root = int.from_bytes(memory[18:22], "big")
        if memory[4:16] != b"ASC-E1.17\0\0\0" or root not in (4, 8):
            return self._refuse("not E1.31")
        self._last_packet = self._now
        self._data_loss = False
        waiting = self._synchronized and not self._forced
        if waiting and self._now - self._last_sync >= 2500:
            self._synchronized = False
        if root == 4:
            if memory[117:123] != b"\x02\xa1\0\0\0\x01":
                return self._refuse("DMP layer")
            return self._handle_dmx(address, memory)
        if int.from_bytes(memory[40:44], "big") != 1:
            return self._refuse("an extended packet that isn't a sync")
        # HandleSynchronization()
        if int.from_bytes(memory[45:47], "big") not in self._sync_addresses:
            return self._refuse("sync of a universe that no source named")
        self._last_sync = self._now
        return self._sync()

    def wait(self, seconds: float) -> None:
        """Run()"""
        self._now += round(seconds * 1000)
        if self._now - self._last_packet >= 2500 and not self._data_loss:
            self._data_loss = True
            self._lose(True, True)

    def _lose(self, of_a: bool, of_b: bool) -> None:
        """SetNetworkDataLossCondition(): the LEDs keep their levels."""
        if of_a and of_b:
            self._data_loss = True
            self._merge_mode = self._synchronized = self._forced = False
            self._priority = 1
        for port in self._ports:
            if not port.sends:
                continue
            for source, lost in ((port.a, of_a), (port.b, of_b)):
                if lost and source.address:
                    source.address, source.name = 0, bytes(16)
                    port.merging = False
            if of_a and of_b:
                port.merging = False
            if not self._merge_mode:
                port.sends = False

    def _priority_timed_out(self, port: Port) -> bool:
        """IsPriorityTimeOut()"""
        ages = [self._now - s.seen for s in (port.a, port.b) if s.address]
        if len(ages) == 2:
            return min(ages) >= 10000
        return len(ages) == 1 and ages[0] > 10000

    def _handle_dmx(self, address: int, memory: bytes) -> None:
        """HandleDmx()"""
        universe = int.from_bytes(memory[113:115], "big")
        levels = memory[126 : 125 + int.from_bytes(memory[123:125], "big")]
        if len(levels) > SLOTS:
            return self._refuse("more than 512 slots")
        cid, priority, sequence = memory[22:38], memory[108], memory[111]
        options = memory[112]
        for port in self._ports:
            if port.universe != universe:
                continue
            a, b = port.a, port.b
            had_a, had_b = bool(a.address), bool(b.address)
            is_a, is_b = (
                (s.address, s.name) == (address, cid) and had
                for s, had in ((a, had_a), (b, had_b))
            )
            known = a if is_a else b if is_b else None
            if known:
                ahead = (sequence - known.sequence + 128) % 256 - 128
                known.sequence = sequence
                if -20 < ahead <= 0:
                    self._refuse("out of sequence")
                    continue
            if options & 0x80:
                self._refuse("preview")
                continue
            if options & 0x40:
                if known:
                    self._lose(is_a, is_b)
                continue
            if self._merge_mode:
                self._check_merge_timeouts(port)
            if priority < self._priority:
                if not self._priority_timed_out(port):
                    self._refuse(f"priority {priority} after {self._priority}")
                    continue
                self._priority = priority
            elif priority > self._priority:
                a.address = b.address = 0
                self._merge_mode = False
                self._priority = priority
            new = known is None
            if known is None:
                if had_a and had_b:
                    return self._refuse("more than two sources")
                known = b if had_a else a
                known.address, known.name = address, cid
            known.sequence, known.seen = sequence, self._now
            merge = had_a or had_b if new else had_a and had_b
            if merge:
                self._merge(port)
            port.take(known, levels, merge)
            self._learn_sync(port, memory, is_a, is_b)
            self._show(port, not self._synchronized)
        if universe not in [port.universe for port in self._ports]:
            self._refuse(f"universe {universe} isn't one of its own")
        return None

    def _learn_sync(self, port: Port, memory: bytes, is_a: bool, is_b: bool) -> None:
        """The end of HandleDmx() and SetSynchronizationAddress()"""
        sync = int.from_bytes(memory[109:111], "big")
        if memory[112] & 0x20:
            self._forced = False
        elif sync and not self._forced:
            if not (is_a or is_b):
                is_a, is_b = bool(port.a.address), bool(port.b.address)
            if is_a:
                self._sync_addresses[0] = sync
            elif is_b:
                self._sync_addresses[1] = sync
            self._forced = self._synchronized = True
