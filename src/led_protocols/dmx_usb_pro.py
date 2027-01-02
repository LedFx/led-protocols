"""DMX USB Pro: the bytes for a box that drives DMX lights from a serial port.

The protocol is Enttec's, for its DMX USB Pro. DMXking documents it for its ultraDMX
boxes. Opening the port and writing to it stay with the caller.

DmxUsbProEncoder has the pictures. ask_manufacturer(), ask_device(),
ask_serial_number() and ask_parameters() are questions to the box, and DmxUsbProReader
finds the answers in what it writes. Ask before the first picture: all but
ask_parameters() end the output until the next one. A box that doesn't know a question
says nothing, so give each a fifth of a second.
"""

import threading
from dataclasses import dataclass, field
from typing import TypeAlias

from led_protocols import _native
from led_protocols._layout import _Layout
from led_protocols._sender import _whole_frame, override
from led_protocols._validation import _a_layout, _integer
from led_protocols.frames import Frame
from led_protocols.sharing import Part, check_can_share

CHANNELS = 512
_START, _END = 0x7E, 0xE7
_MAX_DATA = 600
_MAX_USER_DATA = 508


def _message(label: int, data: bytes = b"") -> bytes:
    head = bytes((_START, label)) + len(data).to_bytes(2, "little")
    return head + data + bytes((_END,))


@dataclass(frozen=True)
class DmxUsbProManufacturer:
    """Who made the box: the number that ESTA gave them, and their name.

    DMXking's is 0x6A6B. Enttec's own boxes don't answer this.
    """

    esta_id: int
    name: str


@dataclass(frozen=True)
class DmxUsbProDevice:
    """Which box of its manufacturer it is. Enttec's own don't answer this.

    DMXking's ultraDMX Pro, with two universes, is 2.
    """

    device_id: int
    name: str


@dataclass(frozen=True)
class DmxUsbProSerialNumber:
    """The eight digits on the box, or None for an old one that has no number."""

    number: str | None


@dataclass(frozen=True, kw_only=True)
class DmxUsbProParameters:
    """The firmware, as (major, minor), and the settings of the DMX output.

    break_time and mark_after_break count in units of 10.67 microseconds. rate is how
    often the box repeats its picture in a second: 1 to 40, or 0 for as often as it can.
    """

    firmware: tuple[int, int]
    break_time: int
    mark_after_break: int
    rate: int
    user_data: bytes = b""


DmxUsbProAnswer: TypeAlias = (
    DmxUsbProManufacturer
    | DmxUsbProDevice
    | DmxUsbProSerialNumber
    | DmxUsbProParameters
)


def ask_manufacturer() -> bytes:
    """The answer is a DmxUsbProManufacturer."""
    return _message(77)


def ask_device() -> bytes:
    """The answer is a DmxUsbProDevice."""
    return _message(78)


def ask_serial_number() -> bytes:
    """The answer is a DmxUsbProSerialNumber. Every DMX USB Pro has to answer it."""
    return _message(10)


def ask_parameters(user_data_size: int = 0) -> bytes:
    """The answer is a DmxUsbProParameters, with so many bytes of user_data."""
    _integer(user_data_size, "user_data_size", 0, _MAX_USER_DATA)
    return _message(3, user_data_size.to_bytes(2, "little"))


def set_parameters(
    *, break_time: int, mark_after_break: int, rate: int, user_data: bytes = b""
) -> bytes:
    """Change the settings of the DMX output: see DmxUsbProParameters.

    There is no answer: ask_parameters() tells whether the box took them. It keeps them
    without power, so send this only to change them, and with the times that it had.
    """
    _integer(break_time, "break_time", 9, 127)
    _integer(mark_after_break, "mark_after_break", 1, 127)
    _integer(rate, "rate", 0, 40)
    if not isinstance(user_data, bytes):
        raise TypeError("user_data must be bytes")
    _integer(len(user_data), "the size of user_data", 0, _MAX_USER_DATA)
    settings = bytes((break_time, mark_after_break, rate))
    return _message(4, len(user_data).to_bytes(2, "little") + settings + user_data)


class DmxUsbProReader:
    """Finds the answers in what the box writes.

    Skips what is no answer to a question above, such as DMX that the box receives, and
    bytes that are no whole message. Use a new one each time you open the port.
    """

    def __init__(self) -> None:
        self._pending = bytearray()

    def feed(self, data: bytes) -> list[DmxUsbProAnswer]:
        """Take the next bytes, in any pieces. Gives the answers that are complete."""
        self._pending += data
        answers: list[DmxUsbProAnswer] = []
        while (message := self._next()) is not None:
            answer = _answer(*message)
            if answer is not None:
                answers.append(answer)
        return answers

    def _next(self) -> tuple[int, bytes] | None:
        """The label and the data of the next whole message."""
        pending = self._pending
        while True:
            start = pending.find(_START)
            del pending[: len(pending) if start < 0 else start]
            if len(pending) < 4:
                return None
            end = 4 + int.from_bytes(pending[2:4], "little")
            if end <= 4 + _MAX_DATA:
                if len(pending) <= end:
                    return None
                if pending[end] == _END:
                    message = pending[1], bytes(pending[4:end])
                    del pending[: end + 1]
                    return message
            # No message begins here, but one may begin within what looked like it.
            del pending[0]


def _answer(label: int, data: bytes) -> DmxUsbProAnswer | None:
    if label == 3 and len(data) >= 5:
        minor, major, break_time, mark_after_break, rate = data[:5]
        return DmxUsbProParameters(
            firmware=(major, minor),
            break_time=break_time,
            mark_after_break=mark_after_break,
            rate=rate,
            user_data=data[5:],
        )
    if label == 10 and len(data) == 4:
        # Two digits in a byte, the last ones first.
        unset = data == b"\xff\xff\xff\xff"
        return DmxUsbProSerialNumber(None if unset else data[::-1].hex())
    if label in (77, 78) and len(data) >= 2:
        number = int.from_bytes(data[:2], "little")
        name = data[2:].split(b"\0")[0].decode(errors="replace")
        if label == 77:
            return DmxUsbProManufacturer(number, name)
        return DmxUsbProDevice(number, name)
    return None


@dataclass(frozen=True)
class DmxUsbProLayout(_Layout):
    """The channels of one light, on one port of the box.

    pixel_count is the number of LEDs in a frame, and start_channel counts from 1. The
    light has to fit in the 512 channels of its port: that is 170 LEDs of three channels,
    or 128 with white. The other settings are those of ArtNetLayout.

    A port has one universe, which has its number.
    """

    _universes = range(1, 3)

    port: int = field(default=1, kw_only=True)
    universe: int = field(init=False, repr=False)
    universe_size: int = field(default=CHANNELS, init=False, repr=False)

    def __post_init__(self) -> None:
        _integer(self.port, "port", 1, 2)
        object.__setattr__(self, "universe", self.port)
        super().__post_init__()

    @override
    def _check_end(self) -> None:
        if self._last_universe != self.port:
            raise ValueError("the light exceeds the 512 channels of its port")


class DmxUsbProEncoder:
    """The pictures for one box, whose lights can share its channels.

    add() gives each light a part of its own to fill. encode() then has all of them, for
    one write to the serial port.

    ports is how many universes the box takes. With 1, the picture goes to all its
    outputs. With 2, for DMXking's ultraDMX Pro and ultraDMX2 PRO, each light names its
    port. The second port of Enttec's DMX USB Pro Mk2 needs a key, and is not served.

    The box repeats its last picture until it gets another one, also when the program is
    gone: write blackout() before you close the port.
    """

    def __init__(self, *, ports: int = 1) -> None:
        _integer(ports, "ports", 1, 2)
        self._ports = ports
        labels = (6,) if ports == 1 else (100, 101)
        # For adding and removing. The engine has a lock of its own.
        self._lock = threading.Lock()
        self._layouts: dict[_native.DmxUsbProEnginePart, DmxUsbProLayout] = {}
        # The data begins with the DMX start code, which is 0 for levels.
        self._engine = _native.DmxUsbProEngine(
            [_message(label, bytes(1 + CHANNELS)) for label in labels]
        )

    def add(self, layout: DmxUsbProLayout) -> Part:
        """Add a light. It shows nothing before its first frame.

        Raises ChannelsTaken if another light has some of its channels.
        """
        _a_layout(layout, DmxUsbProLayout)
        if layout.port > self._ports:
            raise ValueError("the box has one port: see ports")
        with self._lock:
            for other in self._layouts.values():
                check_can_share(layout, other)
            native = self._engine.add(
                layout.pixel_count * layout._levels_each,
                layout.port,
                layout.start_channel,
                min(layout.pixels_per_device, layout.pixel_count),
                layout.pre_amble,
                layout.post_amble,
                layout.color_order,
                layout.white_mode,
            )
            self._layouts[native] = layout

        def normalized(frame: Frame) -> Frame:
            return _whole_frame(
                frame, layout.pixel_count, layout._levels_each, rows=True
            )

        return Part(layout, native, normalized, lambda: self._remove(native))

    def _remove(self, native: _native.DmxUsbProEnginePart) -> None:
        with self._lock:
            if self._layouts.pop(native, None) is not None:
                native.remove()

    def encode(self) -> bytes:
        """One picture of all lights. One without a new frame shows its last.

        518 bytes for each port, or none before the first frame.
        """
        return self._engine.encode()

    def blackout(self) -> bytes:
        """All lights dark. The next encode() has their last levels again."""
        return self._engine.blackout()
