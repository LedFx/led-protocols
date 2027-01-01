"""A light with WLED 16.1.0: DDP, E1.31, Art-Net, UDP realtime and Adalight.

A port of wled00/udp.cpp, e131.cpp, wled_serial.cpp and
src/dependencies/e131/ESPAsyncE131.cpp, in original/ with their license. Each method names the function that it follows.
"""

DDP_PORT = 4048
SACN_PORT = 5568
ART_NET_PORT = 6454
REALTIME_PORT = 21324
RAW_PORT = 19446
# Not a number of UDP: the bytes of the serial port.
SERIAL_PORT = 0

# const.h
SINGLE_RGB = 1
SINGLE_DRGB = 2
MULTIPLE_RGB = 4
MULTIPLE_DRGB = 5
MULTIPLE_RGBW = 6
MODE_UDP = 2
MODE_RAW = 3
MODE_E131 = 4
MODE_ADALIGHT = 5
MODE_ART_NET = 6
MODE_DDP = 8
UNIVERSES = 12
CHANNELS = 512

FOREVER = 0xFFFFFFFF
OWN_COLOR = (255, 160, 0, 0)
# What the light reads of a datagram on its UDP ports: WiFiUdp.cpp of arduino-esp32.
UDP_READS = 1460
# What stands behind a packet that is too short. In the light it is anything.
BEHIND = bytes(66000)


class Wled:
    """One WLED light. ``port`` is where receive() takes its datagrams.

    WLED takes DDP, E1.31 and Art-Net in a task of their own, and shows them when its
    loop comes by the next time. Here that is at once, so that a test need not wait.
    With ``busy`` it is in wait(), as on a light whose packets come close together.
    """

    def __init__(
        self,
        leds: int,
        *,
        port: int = REALTIME_PORT,
        dmx_mode: int = MULTIPLE_RGB,
        dmx_address: int = 1,
        universe: int = 1,
        skip_out_of_sequence: bool = False,
        priority: int = 0,
        busy: bool = False,
    ) -> None:
        self.port = port
        self.busy = busy
        self.dmx_mode = dmx_mode
        self.dmx_address = dmx_address
        self.universe = universe
        self.skip_out_of_sequence = skip_out_of_sequence
        self.priority = priority
        self.brightness = 128
        self.mode = 0
        self.refused: list[str] = []
        self._now = 10000
        self._timeout = 0
        self._last_show = 0
        self._new_data = False
        self._seen_push = False
        self._sequences = [0] * UNIVERSES
        self._highest = (0, 0)
        self._serial = bytearray()
        self._buffer = [(0, 0, 0, 0)] * leds
        self._shown = list(self._buffer)

    @property
    def leds(self) -> list[tuple[int, ...]]:
        """Red, green, blue and white. Without realtime data it shows its own color."""
        return list(self._shown) if self.mode else [OWN_COLOR] * len(self._shown)

    def receive(self, data: bytes) -> None:
        self.receive_at(self.port, data)

    def receive_at(self, port: int, data: bytes) -> None:
        if port == SERIAL_PORT:
            self._handle_serial(data)
            self._loop()
        elif port in (DDP_PORT, SACN_PORT, ART_NET_PORT):
            self._parse_packet(port, data)
            if not self.busy:
                self._loop()
        else:
            self._loop()
            self._handle_notifications(port, data[:UDP_READS])

    def wait(self, seconds: float) -> None:
        """Let time pass. New data of DDP, E1.31 and Art-Net shows after 16 ms."""
        self._now += round(seconds * 1000)
        self._loop()

    def _refuse(self, why: str) -> None:
        self.refused.append(why)

    def _show(self) -> None:
        self._shown = list(self._buffer)
        self._last_show = self._now

    def _loop(self) -> None:
        """The start of handleNotifications(), which runs all the time."""
        if self._new_data and self._now - self._last_show >= 16:
            self._new_data = False
            self._show()
        if self.mode and self._now > self._timeout:
            # exitRealtime()
            self._timeout = 0
            self.mode = 0
            self._show()

    def _realtime_lock(self, milliseconds: int, mode: int) -> None:
        if not self.mode:
            self._buffer = [(0, 0, 0, 0)] * len(self._buffer)
        if self._timeout != FOREVER:
            forever = milliseconds in (255001, 65000)
            self._timeout = FOREVER if forever else self._now + milliseconds
        self.mode = mode

    def _set_realtime_pixel(self, index: int, color: bytes) -> None:
        index &= 0xFFFF
        if index < len(self._buffer):
            red, green, blue = color[:3]
            self._buffer[index] = (red, green, blue, color[3] if len(color) > 3 else 0)

    def _handle_notifications(self, port: int, data: bytes) -> None:
        if port == RAW_PORT:
            if len(data) < 3:
                return self._refuse("raw: less than one LED")
            self._realtime_lock(2500, MODE_RAW)
            self._set_from(0, data, 0, len(data) - 2, 3)
            return self._show()
        if not data:
            return self._refuse("empty")
        kind = data[0]
        if not 0 < kind < 6:
            return self._refuse(f"realtime: no protocol {kind}")
        if len(data) < 2:
            return self._refuse("realtime: no timeout")
        if data[1] == 0:
            self._timeout = 0
            return None
        self._realtime_lock(data[1] * 1000 + 1, MODE_UDP)
        size = len(data)
        if kind == 1 and size > 5:  # WARLS
            for at in range(2, size - 3, 4):
                self._set_realtime_pixel(data[at], data[at + 1 : at + 4])
        elif kind == 2 and size > 4:  # DRGB
            self._set_from(0, data, 2, size - 2, 3)
        elif kind == 3 and size > 5:  # DRGBW
            self._set_from(0, data, 2, size - 3, 4)
        elif kind == 4 and size > 6:  # DNRGB
            self._set_from(int.from_bytes(data[2:4], "big"), data, 4, size - 2, 3)
        elif kind == 5 and size > 7:  # DNRGBW
            self._set_from(int.from_bytes(data[2:4], "big"), data, 4, size - 2, 4)
        else:
            self._refuse("realtime: no LED in the packet")
        self._show()

    def _set_from(
        self, led: int, data: bytes, start: int, end: int, channels: int
    ) -> None:
        memory = data + BEHIND[:4]
        for at in range(start, end, channels):
            if led >= len(self._buffer):
                break
            self._set_realtime_pixel(led, memory[at : at + channels])
            led += 1

    def _handle_serial(self, data: bytes) -> None:
        """handleSerial(). Here a header is read at once, there byte by byte."""
        self._serial += data
        while self._serial:
            kind = b"\xc9\xda" if self._serial[0] == 0xC9 else b"Ada"
            head = bytes(self._serial[: len(kind)])
            if head != kind[: len(head)]:
                # It drops the byte that doesn't fit too.
                fits = next(i for i, byte in enumerate(head) if byte != kind[i])
                self._refuse(f"serial: {head[: fits + 1]!r}")
                del self._serial[: fits + 1]
                continue
            size = len(kind) + (3 if kind == b"Ada" else 2)
            if len(self._serial) < size:
                break
            high, low = self._serial[len(kind) : len(kind) + 2]
            if kind == b"Ada":
                count = 256 * high + low + 1
                if self._serial[5] != high ^ low ^ 0x55:
                    self._refuse("serial: checksum")
                    del self._serial[:size]
                    continue
            else:
                count = 256 * high // 3 + low // 3 or 65536
            if len(self._serial) < size + 3 * count:
                break
            frame = bytes(self._serial[size : size + 3 * count])
            del self._serial[: size + 3 * count]
            for led in range(count):
                self._set_realtime_pixel(led, frame[3 * led : 3 * led + 3])
            # Only now, so the frame that wakes the light is cleared with the strip.
            self._realtime_lock(2500, MODE_ADALIGHT)
            self._show()

    def _parse_packet(self, port: int, data: bytes) -> None:
        """ESPAsyncE131::parsePacket()"""
        memory = data + BEHIND
        if len(data) >= 16 and memory[4:16] == b"ASC-E1.17\0\0\0":
            if (
                memory[18:22] == b"\0\0\0\4"
                and memory[40:44] == b"\0\0\0\2"
                and memory[117] == 2
                and memory[125] == 0
            ):
                return self._e131(memory)
            why = "E1.31: not a data packet with levels"
        elif len(data) >= 10 and memory[:8] == b"Art-Net\0":
            opcode = int.from_bytes(memory[8:10], "little")
            if opcode == 0x5000:
                return self._art_net(memory)
            if opcode == 0x2000:
                return None  # ArtPoll: it answers, and its LEDs stay as they are
            why = f"Art-Net: opcode {opcode:#06x}"
        else:
            why = "neither E1.31 nor Art-Net"
        if port == DDP_PORT:
            return self._ddp(data)
        return self._refuse(why)

    def _ddp(self, data: bytes) -> None:
        """handleDDPPacket()"""
        if len(data) < 10:
            return self._refuse("DDP: header too short")
        flags, sequence, data_type, destination = data[:4]
        offset = int.from_bytes(data[4:8], "big")
        length = int.from_bytes(data[8:10], "big")
        if destination in (246, 250, 251):
            return self._refuse(f"DDP: destination {destination}")
        if flags & 0x06:
            return self._refuse("DDP: query or reply")
        push = bool(flags & 0x01)
        if not push and flags & 0x08:
            return self._refuse("DDP: from storage")
        sequence &= 0xF
        last = self._sequences[0]
        if self.skip_out_of_sequence and last and sequence:
            if last > 5:
                late = last - 5 < sequence < last
            else:
                late = sequence > 10 + last or sequence < last
            if late:
                return self._refuse(f"DDP: sequence {sequence} after {last}")
        channels = 4 if data_type >> 3 & 0b111 == 0b011 else 3
        first = offset // channels + self.dmx_address // channels
        start = 10 + (4 if flags & 0x10 else 0)
        if len(data) < start + length:
            return self._refuse("DDP: shorter than its header says")
        if self.mode != MODE_DDP:
            self._seen_push = False
        self._realtime_lock(2500, MODE_DDP)
        for led in range(length // channels):
            at = start + led * channels
            self._set_realtime_pixel(first + led, data[at : at + channels])
        self._seen_push |= push
        if push or not self._seen_push:
            self._new_data = True
            if sequence:
                self._sequences[0] = sequence
        return None

    def _art_net(self, memory: bytes) -> None:
        """The part of handleE131Packet() for Art-Net"""
        universe = int.from_bytes(memory[14:16], "little")
        length = int.from_bytes(memory[16:18], "big")
        self._universe(universe, memory[12], length, memory[18:], MODE_ART_NET)

    def _e131(self, memory: bytes) -> None:
        """The part of handleE131Packet() for E1.31"""
        if memory[112] & 0x80:
            return self._refuse("E1.31: preview")
        length = int.from_bytes(memory[123:125], "big") - 1
        if length <= 0:
            return self._refuse("E1.31: no levels")
        if self.priority:
            priority = memory[108]
            if priority < self.priority or priority < self._highest_priority():
                return self._refuse(f"E1.31: priority {priority}")
            self._highest = (priority, self._now // 1000)
        universe = int.from_bytes(memory[113:115], "big")
        return self._universe(universe, memory[111], length, memory[125:], MODE_E131)

    def _highest_priority(self) -> int:
        """E131Priority::get(): it holds for three seconds."""
        priority, since = self._highest
        return 0 if self._now // 1000 > since + 3 else priority

    def _universe(
        self, universe: int, sequence: int, length: int, slots: bytes, mode: int
    ) -> None:
        """The rest of handleE131Packet()"""
        index = universe - self.universe
        if not 0 <= index < UNIVERSES:
            return self._refuse(f"universe {universe} isn't one of its own")
        last = self._sequences[index]
        if self.skip_out_of_sequence and 20 < sequence < last < 250:
            return self._refuse(f"sequence {sequence} after {last}")
        self._sequences[index] = sequence
        return self._dmx(index, length, slots, mode)

    def _dmx(self, index: int, length: int, slots: bytes, mode: int) -> None:
        """handleDMXData(). In E1.31 the start code stands before the first slot."""
        address = self.dmx_address
        from_one = 0 if address == 0 else 1
        available = length - address + from_one if length >= address else 0
        first = address - 1 if mode == MODE_ART_NET and address > 0 else address
        if self.dmx_mode in (SINGLE_RGB, SINGLE_DRGB):
            dimmer = self.dmx_mode == SINGLE_DRGB
            if index != 0 or available < 3 + dimmer:
                return self._refuse("DMX: not the channels of a single color")
            self._realtime_lock(2500, mode)
            if dimmer:
                self.brightness = slots[first]
                first += 1
            white = slots[first + 3] if available > 3 + dimmer else 0
            color = slots[first : first + 3] + bytes([white])
            for led in range(len(self._buffer)):
                self._set_realtime_pixel(led, color)
            self._new_data = True
            return None
        channels = 4 if self.dmx_mode == MULTIPLE_RGBW else 3
        dimmer = self.dmx_mode == MULTIPLE_DRGB
        if index == 0:
            if available < 1:
                return self._refuse("DMX: ends before the first channel")
            previous = 0
            total = (available - dimmer) // channels
        else:
            in_first = (CHANNELS - address + from_one - dimmer) // channels
            previous = in_first + (index - 1) * (CHANNELS // channels)
            total = previous + length // channels
        if previous >= len(self._buffer):
            return self._refuse("DMX: a universe behind the last LED")
        self._realtime_lock(2500, mode)
        if index:
            first = 0 if mode == MODE_ART_NET else 1
        elif dimmer:
            self.brightness = slots[first]
            first += 1
        for led in range(previous, min(total, len(self._buffer))):
            self._set_realtime_pixel(led, slots[first : first + channels])
            first += channels
        self._new_data = True
        return None
