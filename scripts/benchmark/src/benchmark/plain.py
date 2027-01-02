"""What a program writes that uses no library: the least that plain Python needs.

All headers are made once. For a frame there is only tobytes(), a slice and send() on a
connected socket, and a new sequence number where the protocol asks for one.
"""

import socket
import struct
import time
from typing import override

import numpy as np

from benchmark.cases import LEDS_PER_UNIVERSE, PROTOCOLS, SLOWER, Case
from benchmark.pictures import Given
from benchmark.sender import Nowhere, Sender

CHANNELS = LEDS_PER_UNIVERSE * 3


class Plain(Sender):
    """Where the headers stay the same: WLED's realtime protocol and Open Pixel Control."""

    def __init__(self, case: Case, host: str, discard: bool) -> None:
        self._floats = case.floats
        self._parts = _parts(case.protocol, case.leds)
        self._sequence = 0
        self._socket: socket.socket | Nowhere
        if discard:
            self._socket = Nowhere()
        else:
            self._socket = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            self._socket.connect((host, PROTOCOLS[case.protocol].port))

    @override
    def send(self, frame: Given) -> None:
        data = (frame.astype(np.uint8) if self._floats else frame).tobytes()
        for header, part in self._parts:
            self._socket.send(header + data[part])

    @override
    def close(self) -> None:
        self._socket.close()


class PlainOsc(Plain):
    """Levels from 0 to 1, as big-endian float32."""

    @override
    def send(self, frame: Given) -> None:
        data = (frame / np.float32(255)).astype(">f4").tobytes()
        for header, part in self._parts:
            self._socket.send(header + data[part])


class PlainDdp(Plain):
    """Packets are numbered from 1 to 15."""

    @override
    def send(self, frame: Given) -> None:
        data = (frame.astype(np.uint8) if self._floats else frame).tobytes()
        for header, part in self._parts:
            self._sequence = header[1] = self._sequence % 15 + 1
            self._socket.send(header + data[part])


class Slowed(PlainDdp):
    """It wastes SLOWER seconds in each call. If the results don't show just that, they are
    worth nothing."""

    @override
    def send(self, frame: Given) -> None:
        end = time.perf_counter() + SLOWER
        while time.perf_counter() < end:
            pass
        super().send(frame)


class PlainArtNet(Plain):
    """The packets of each universe are numbered from 1 to 255."""

    @override
    def send(self, frame: Given) -> None:
        data = (frame.astype(np.uint8) if self._floats else frame).tobytes()
        self._sequence = self._sequence % 255 + 1
        for header, part in self._parts:
            header[12] = self._sequence
            self._socket.send(header + data[part])


class PlainSacn(Plain):
    """The packets of each universe are numbered from 0 to 255."""

    @override
    def send(self, frame: Given) -> None:
        data = (frame.astype(np.uint8) if self._floats else frame).tobytes()
        self._sequence = (self._sequence + 1) % 256
        for header, part in self._parts:
            header[111] = self._sequence
            self._socket.send(header + data[part])


PLAIN_SENDERS: dict[str, type[Plain]] = {
    "sacn": PlainSacn,
    "artnet": PlainArtNet,
    "ddp": PlainDdp,
    "realtime": Plain,
    "opc": Plain,
    "osc": PlainOsc,
    "osc-all": PlainOsc,
}


def _parts(protocol: str, leds: int) -> list[tuple[bytearray, slice]]:
    """The header of each packet of a frame, and which bytes come after it."""
    size, total = {
        "sacn": (CHANNELS, leds * 3),
        "artnet": (CHANNELS, leds * 3),
        "ddp": (1440, leds * 3),
        "realtime": (485 * 3, leds * 3),  # WLED reads 1460 bytes of a packet.
        "opc": (leds * 3, leds * 3),
        "osc": (12, leds * 12),
        "osc-all": (leds * 12, leds * 12),
    }[protocol]
    parts = []
    for index, first in enumerate(range(0, total, size)):
        length = min(size, total - first)
        match protocol:
            case "sacn":
                header = _sacn(index + 1, length)
            case "artnet":
                header = b"Art-Net\0" + struct.pack(
                    "<HBBBBHBB", 0x5000, 0, 14, 0, 0, index, length >> 8, length & 255
                )
            case "ddp":
                last = 0x01 if first + size >= total else 0
                header = struct.pack(">BBBBIH", 0x40 | last, 0, 0x0B, 1, first, length)
            case "realtime":
                header = struct.pack(">BBH", 4, 2, first // 3)
            case "opc":
                header = struct.pack(">BBH", 0, 0, length)
            case "osc":
                header = _text(f"/led/{index}") + _text(",fff")
            case _:
                header = _text("/leds") + _text("," + "[fff]" * leds)
        parts.append((bytearray(header), slice(first, first + length)))
    return parts


def _sacn(universe: int, length: int) -> bytes:
    """E1.31's three layers: root, framing and DMP."""
    total = 126 + length

    def rest(start: int) -> int:
        return 0x7000 | (total - start)

    return (
        struct.pack(">HH12sHI16s", 16, 0, b"ASC-E1.17", rest(16), 4, b"benchmark")
        + struct.pack(">HI64sBHBBH", rest(38), 2, b"benchmark", 100, 0, 0, 0, universe)
        + struct.pack(">HBBHHHB", rest(115), 2, 0xA1, 0, 1, length + 1, 0)
    )


def _text(text: str) -> bytes:
    """A string of OSC: at least one zero after it, and a length that 4 divides."""
    data = text.encode()
    return data + bytes(4 - len(data) % 4)
