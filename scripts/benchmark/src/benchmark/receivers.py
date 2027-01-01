"""What listens at the other end: the recorder of native/bench/receiver."""

import json
import multiprocessing
import os
import socket
import struct
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Self, TypedDict

from benchmark.cases import PROTOCOLS, Case
from benchmark.native import REPOSITORY


class Counted(TypedDict):
    packets: int
    bytes: int
    kernel_drops: int | None


class Recorder:
    """Takes what arrives at a port, on a core of its own, which it keeps busy."""

    def __init__(self, port: int, core: int, file: Path | None = None) -> None:
        program = REPOSITORY / "native/target/release/ledfx-receiver"
        arguments = [str(program), str(port), "batched"]
        self._process = subprocess.Popen(
            arguments if file is None else [*arguments, str(file)],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            text=True,
        )
        assert self._process.stdout is not None
        if not self._process.stdout.readline():
            raise RuntimeError("the recorder did not start")
        os.sched_setaffinity(self._process.pid, {core})

    def stop(self) -> Counted:
        output, _ = self._process.communicate("stop\n", timeout=60)
        if self._process.returncode:
            raise RuntimeError("the recorder failed")
        counted: Counted = json.loads(output)
        return counted

    def __enter__(self) -> Self:
        return self

    def __exit__(self, *_: object) -> None:
        if self._process.poll() is None:
            self._process.kill()
            self._process.communicate()


class Sink:
    """Reads TCP connections to their end, for the senders that use them. Like the
    recorder it never sleeps, so that no sender pays for waking it."""

    def __init__(self, port: int, core: int) -> None:
        context = multiprocessing.get_context("fork")
        self._connections = context.Value("q", 0)
        listener = listen(port, stream=True)
        listener.setblocking(False)
        self._process = context.Process(
            target=self._read, args=(listener, core), daemon=True
        )
        self._process.start()
        listener.close()

    def _read(self, listener: socket.socket, core: int) -> None:
        os.sched_setaffinity(0, {core})
        buffer = bytearray(1 << 20)
        connection = None
        while True:
            try:
                if connection is None:
                    connection, _ = listener.accept()
                    connection.setblocking(False)
                    self._connections.value += 1
                # With MSG_TRUNC Linux throws the bytes away without copying them.
                elif not connection.recv_into(buffer, 0, socket.MSG_TRUNC):
                    connection = None
            except BlockingIOError:
                continue
            except ConnectionResetError:
                connection = None

    def stop(self) -> int:
        """How many connections there were."""
        self._process.terminate()
        self._process.join()
        return int(self._connections.value)


def listen(port: int, stream: bool = False) -> socket.socket:
    kind = socket.SOCK_STREAM if stream else socket.SOCK_DGRAM
    listener = socket.socket(socket.AF_INET, kind)
    listener.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    listener.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, 16 << 20)
    listener.bind(("127.0.0.1", port))
    if stream:
        listener.listen()
    return listener


@dataclass(frozen=True)
class Packet:
    """nanoseconds is the kernel's time of arrival, since 1970."""

    nanoseconds: int
    content: bytes


def read(file: Path) -> list[Packet]:
    """The packets of a recording: a pcapng file, of which this reads what it has."""
    data = memoryview(file.read_bytes())
    packets = []
    at = 0
    while at < len(data):
        kind, size = struct.unpack_from("<II", data, at)
        if kind == 6:
            high, low, captured = struct.unpack_from("<III", data, at + 12)
            content = bytes(data[at + 28 + 28 : at + 28 + captured])
            packets.append(Packet(high << 32 | low, content))
        at += size
    return packets


class Wire:
    """Every packet that leaves through any interface, as the system sees it."""

    _OUTGOING = 4

    def __init__(self) -> None:
        every_protocol = socket.htons(3)
        self._socket = socket.socket(
            socket.AF_PACKET, socket.SOCK_DGRAM, every_protocol
        )
        self._socket.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, 8 << 20)
        self._socket.settimeout(0.2)

    def packets(self, port: int) -> list[tuple[str, bytes]]:
        """Destination and content of the packets to this port, until none comes."""
        found: list[tuple[str, bytes]] = []
        while True:
            try:
                packet, address = self._socket.recvfrom(65535)
            except TimeoutError:
                return found
            if address[2] != self._OUTGOING:
                continue
            if address[0] not in ("lo", "d0", "d1") or packet[0] >> 4 != 4:
                raise RuntimeError(f"a packet left through {address[0]}")
            header = (packet[0] & 15) * 4
            if int.from_bytes(packet[header + 2 : header + 4]) != port:
                continue
            tcp = packet[9] == socket.IPPROTO_TCP
            size = (packet[header + 12] >> 4) * 4 if tcp else 8
            if content := packet[header + size :]:
                found.append((socket.inet_ntoa(packet[16:20]), content))

    def close(self) -> None:
        self._socket.close()


def port_of(case: Case) -> int:
    return PROTOCOLS[case.protocol].port
