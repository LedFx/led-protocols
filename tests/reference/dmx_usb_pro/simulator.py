"""A DMX USB Pro and the lights on its DMX lines, from the makers' documents.

SOURCE.md names them. Numbers in the comments are the sections of Enttec's API 1.44.
Time stands still but in run(): the box sends by itself, so what the lights show depends
on how long one waits.
"""

from dataclasses import dataclass, field

START = 0x7E
END = 0xE7
LONGEST_DATA = 600
NANOSECONDS = 1_000_000_000
# Break and mark after break are set in this unit: 10.67 microseconds.
TIME_UNIT = 10_670
# DMX512 sends 250,000 bits a second, and eleven for each slot.
SLOT = 44_000


def message(label: int, data: bytes = b"") -> bytes:
    """Application Message Format: both sides write in it."""
    head = bytes((START, label)) + len(data).to_bytes(2, "little")
    return head + data + bytes((END,))


@dataclass(frozen=True)
class Identity:
    """The answer to label 77 or 78: a number and a name."""

    number: int
    name: bytes


@dataclass
class Fixture:
    """A light on a DMX line: a PAR, or a bar of several LEDs.

    chart has a letter for each channel from the address on: R, G, B and W, and any
    other letter for a channel that isn't a color. An LED ends where a color repeats.
    """

    address: int
    chart: str
    levels: bytearray = field(init=False)

    def __post_init__(self) -> None:
        if not 1 <= self.address <= 513 - len(self.chart):
            raise ValueError("the light is not within the 512 channels")
        self.levels = bytearray(len(self.chart))

    def take(self, packet: bytes) -> None:
        """A packet of the line. Only start code 0 has levels."""
        if packet[0] != 0:
            return
        received = packet[self.address : self.address + len(self.chart)]
        # A light keeps what it has in the channels that a short packet doesn't reach.
        self.levels[: len(received)] = received

    @property
    def leds(self) -> list[tuple[int, ...]]:
        """Red, green, blue and, if it has one, white of each LED."""
        leds: list[dict[str, int]] = []
        for color, level in zip(self.chart, self.levels, strict=True):
            if color not in "RGBW":
                continue
            if not leds or color in leds[-1]:
                leds.append({})
            leds[-1][color] = level
        return [tuple(led[c] for c in "RGBW" if c in led) for led in leds]

    @property
    def other_channels(self) -> list[int]:
        """The channels that are no color: a dimmer, a strobe, a program."""
        pairs = zip(self.chart, self.levels, strict=True)
        return [level for color, level in pairs if color not in "RGBW"]


@dataclass
class Port:
    """One DMX output and the lights on its line."""

    lights: list[Fixture] = field(default_factory=list)
    # The start code and the channels that it repeats, or nothing while it receives.
    packet: bytes | None = None
    due: int = 0
    # When each packet went out, in nanoseconds.
    sent_at: list[int] = field(default_factory=list)


class DmxUsbPro:
    """The box. With `ports=2`, a manufacturer and a device it is an ultraDMX Pro."""

    def __init__(
        self,
        *lights: Fixture,
        second_port: tuple[Fixture, ...] | None = None,
        firmware: tuple[int, int] = (1, 44),
        serial_number: bytes = b"\xff\xff\xff\xff",
        manufacturer: Identity | None = None,
        device: Identity | None = None,
        rate: int = 40,
    ) -> None:
        self.ports = [Port(list(lights))]
        if second_port is not None:
            self.ports.append(Port(list(second_port)))
        self.firmware = firmware
        self.serial_number = serial_number
        self.manufacturer = manufacturer
        self.device = device
        self.break_time = 9
        self.mark_after_break = 1
        self.rate = rate
        self.user_data = b""
        self.now = 0
        self._refused: list[str] = []
        self._answers = bytearray()
        # Of the message that is arriving: nothing of it, or all since the start byte.
        self._message = bytearray()
        self._lost = False

    # What a `Light` has.

    @property
    def leds(self) -> list[tuple[int, ...]]:
        """The LEDs of all lights, those on the first line first."""
        return [
            led for port in self.ports for light in port.lights for led in light.leds
        ]

    @property
    def refused(self) -> list[str]:
        return self._refused

    def receive(self, data: bytes) -> None:
        """The next bytes of the serial port, in any pieces."""
        for byte in data:
            self._take(byte)

    # What this box has besides.

    def run(self, seconds: float) -> None:
        """Let time pass. Each output that is on repeats its packet at the set rate."""
        end = self.now + round(seconds * NANOSECONDS)
        for port in self.ports:
            while port.packet is not None and port.due <= end:
                self._send(port)
        self.now = end

    def answers(self) -> bytes:
        """What it has written to the computer since the last call."""
        written = bytes(self._answers)
        self._answers.clear()
        return written

    @property
    def sending(self) -> list[bool]:
        """Which ports are outputs now. The others receive."""
        return [port.packet is not None for port in self.ports]

    # Application Message Format: start byte, label, length, data, end byte.

    def _take(self, byte: int) -> None:
        pending = self._message
        if not pending and byte != START:
            # The document doesn't say what happens with bytes between messages.
            if not self._lost:
                self._refused.append("bytes outside of a message")
            self._lost = True
            return
        self._lost = False
        pending.append(byte)
        if len(pending) < 4:
            return
        length = int.from_bytes(pending[2:4], "little")
        if length > LONGEST_DATA:
            self._refused.append(f"{length} bytes of data: the most is {LONGEST_DATA}")
            pending.clear()
        elif len(pending) == length + 5:
            label, data = pending[1], bytes(pending[4:-1])
            pending.clear()
            if byte != END:
                self._refused.append(f"label {label}: no end byte after the data")
            else:
                self._handle(label, data)

    def _handle(self, label: int, data: bytes) -> None:
        sizes = self._sizes().get(label)
        if sizes is None:
            # Firmware Varieties: "will ignore any unsupported application messages".
            self._refused.append(f"label {label} is not supported")
            return
        if len(data) not in sizes:
            self._refused.append(f"label {label}: {len(data)} bytes of data")
            return
        if label in (6, 100, 101):
            self._output(label, data)
            return
        if label == 3:
            self._get_parameters(data)
            return
        # 8: any other request ends the output, and the ports receive.
        for port in self.ports:
            port.packet = None
        if label == 4:
            self._set_parameters(data)
        elif label == 10:
            self._answer(10, self.serial_number)
        elif label == 77 and self.manufacturer:
            self._answer(77, self._identity(self.manufacturer))
        elif label == 78 and self.device:
            self._answer(78, self._identity(self.device))

    def _sizes(self) -> dict[int, range]:
        """The labels that this box knows, and how many bytes of data they have."""
        sizes = {
            1: range(1),
            2: range(64, 65),
            3: range(2, 3),
            4: range(5, 5 + 509),
            6: range(25, 514),
            10: range(1),
        }
        # Firmware Varieties: with and without RDM.
        if self.firmware[0] == 2:
            sizes |= {7: range(1, 514), 11: range(38, 39)}
        else:
            sizes |= {8: range(1, 2)}
        # The USB protocol extensions, and DMXking's two universes.
        if self.manufacturer:
            sizes[77] = range(1)
        if self.device:
            sizes[78] = range(1)
        if len(self.ports) == 2:
            sizes |= {100: range(25, 514), 101: range(25, 514)}
        return sizes

    def _answer(self, label: int, data: bytes) -> None:
        self._answers += message(label, data)

    @staticmethod
    def _identity(identity: Identity) -> bytes:
        return identity.number.to_bytes(2, "little") + identity.name[:32]

    def _get_parameters(self, data: bytes) -> None:
        """4 and 5."""
        size = int.from_bytes(data, "little")
        if size > 508:
            self._refused.append(f"label 3: {size} bytes of user configuration")
            return
        major, minor = self.firmware
        times = (self.break_time, self.mark_after_break, self.rate)
        user_data = self.user_data[:size].ljust(size, b"\0")
        self._answer(3, bytes((minor, major, *times)) + user_data)

    def _set_parameters(self, data: bytes) -> None:
        """6."""
        size = int.from_bytes(data[:2], "little")
        break_time, mark_after_break, rate = data[2:5]
        if size != len(data) - 5:
            self._refused.append("label 4: another size of user configuration")
        elif not 9 <= break_time <= 127:
            self._refused.append(f"label 4: a break time of {break_time}")
        elif not 1 <= mark_after_break <= 127:
            self._refused.append(f"label 4: a mark after break of {mark_after_break}")
        elif rate > 40:
            self._refused.append(f"label 4: a rate of {rate}")
        else:
            self.break_time = break_time
            self.mark_after_break = mark_after_break
            self.rate = rate
            self.user_data = data[5:]

    def _output(self, label: int, data: bytes) -> None:
        """8, and labels 100 and 101 of DMXking: the same for one of two universes."""
        # After label 6 an ultraDMX Pro has one universe on all its outputs.
        ports = self.ports if label == 6 else [self.ports[label - 100]]
        for port in ports:
            starts = port.packet is None
            port.packet = data
            if starts:
                port.due = self.now
                self._send(port)

    def _send(self, port: Port) -> None:
        """One packet on the line, and when the next one is due."""
        packet = port.packet
        if packet is None:
            return
        port.sent_at.append(port.due)
        for light in port.lights:
            light.take(packet)
        takes = (self.break_time + self.mark_after_break) * TIME_UNIT
        takes += len(packet) * SLOT
        # 6: with a rate of 0 they follow each other without a pause.
        port.due += max(takes, NANOSECONDS // self.rate) if self.rate else takes
