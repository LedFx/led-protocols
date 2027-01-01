"""The recorder keeps what arrives, when it arrived, and how much the system dropped.

Run after cargo build --release --bin ledfx-receiver.
"""

import json
import signal
import socket
import struct
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from typing import NamedTuple, TypedDict

BINARY = Path(__file__).resolve().parents[2] / "target/release/ledfx-receiver"
LINUX = sys.platform == "linux"


class Ready(TypedDict):
    port: int
    clock: str


class Result(TypedDict):
    packets: int
    bytes: int
    kernel_drops: int | None


class Datagram(NamedTuple):
    nanoseconds: int
    source: tuple[str, int]
    destination: tuple[str, int]
    content: bytes


def start(*arguments: str) -> tuple[subprocess.Popen[str], Ready]:
    process = subprocess.Popen(
        [str(BINARY), *arguments],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        text=True,
    )
    assert process.stdout is not None
    ready: Ready = json.loads(process.stdout.readline())
    return process, ready


def stop(process: subprocess.Popen[str]) -> Result:
    output, _ = process.communicate("stop\n", timeout=10)
    assert process.returncode == 0
    result: Result = json.loads(output)
    return result


def blocks(data: bytes) -> list[tuple[int, bytes]]:
    """Kind and body of each block of a pcapng file."""
    found = []
    while data:
        kind, size = struct.unpack_from("<II", data)
        assert size % 4 == 0 and data[size - 4 : size] == data[4:8]
        found.append((kind, data[8 : size - 4]))
        data = data[size:]
    return found


def options(data: bytes) -> dict[int, bytes]:
    found = {}
    while True:
        code, size = struct.unpack_from("<HH", data)
        if code == 0:
            assert data == bytes(4)
            return found
        found[code] = data[4 : 4 + size]
        data = data[4 + (size + 3 & ~3) :]


def datagram(body: bytes) -> Datagram:
    interface, high, low, captured, original = struct.unpack_from("<IIIII", body)
    assert interface == 0 and captured == original
    packet = body[20 : 20 + captured]
    assert packet[0] == 0x45 and packet[9] == socket.IPPROTO_UDP
    assert struct.unpack_from("!H", packet, 2) == (captured,)
    total = sum(struct.unpack("!10H", packet[:20]))
    assert (total & 0xFFFF) + (total >> 16) == 0xFFFF
    source, destination, size, _ = struct.unpack_from("!HHHH", packet, 20)
    assert size == captured - 20
    return Datagram(
        high << 32 | low,
        (socket.inet_ntoa(packet[12:16]), source),
        (socket.inet_ntoa(packet[16:20]), destination),
        packet[28:],
    )


class ReceiverTests(unittest.TestCase):
    def test_it_writes_every_datagram_with_its_sender_and_time(self) -> None:
        contents = [b"", b"a", b"four", bytes(range(256)) * 5, b"\xff" * 1472]
        for backend in ("portable", "batched"):
            with (
                self.subTest(backend=backend),
                tempfile.TemporaryDirectory() as folder,
                socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as one,
                socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as two,
            ):
                one.bind(("127.0.0.1", 0))
                two.bind(("127.0.0.1", 0))
                file = Path(folder) / "recording.pcapng"
                process, ready = start("0", backend, str(file))
                to = ("127.0.0.1", ready["port"])
                before = time.time_ns()
                for content in contents:
                    for sender in (one, two):
                        sender.sendto(content, to)
                    time.sleep(0.01)
                result = stop(process)
                after = time.time_ns()

                kernel = backend == "batched" and LINUX
                self.assertEqual(
                    ready["clock"], "SO_TIMESTAMPNS" if kernel else "program"
                )
                size = 2 * sum(map(len, contents))
                self.assertEqual((result["packets"], result["bytes"]), (10, size))

                (section, head), (interface, about), *rest = blocks(file.read_bytes())
                self.assertEqual((section, interface), (0x0A0D0D0A, 1))
                self.assertEqual(head[:8], bytes.fromhex("4d3c2b1a01000000"))
                self.assertEqual(struct.unpack_from("<H", about), (101,))
                described = options(about[8:])
                self.assertEqual(
                    described[3].decode(), f"time of arrival: {ready['clock']}"
                )
                self.assertEqual(described[9], bytes([9]))
                packets = [datagram(body) for kind, body in rest if kind == 6]
                for sender in (one, two):
                    source = sender.getsockname()
                    self.assertEqual(
                        [p.content for p in packets if p.source == source], contents
                    )
                self.assertEqual({packet.destination for packet in packets}, {to})
                times = [packet.nanoseconds for packet in packets]
                self.assertEqual(times, sorted(times))
                self.assertLess(before, times[0])
                self.assertLess(times[-1], after)
                # The pauses between the contents are in the times.
                self.assertGreaterEqual(times[-1] - times[0], 40_000_000)
                if LINUX:
                    kind, statistics = rest[-1]
                    self.assertEqual(kind, 5)
                    self.assertEqual(options(statistics[12:])[5], bytes(8))

    @unittest.skipUnless(LINUX, "only Linux says what it dropped")
    def test_it_counts_what_the_system_dropped(self) -> None:
        for backend in ("portable", "batched"):
            with (
                self.subTest(backend=backend),
                socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sender,
            ):
                process, ready = start("0", backend)
                process.send_signal(signal.SIGSTOP)
                sent = 40_000
                for _ in range(sent):
                    sender.sendto(bytes(1000), ("127.0.0.1", ready["port"]))
                process.send_signal(signal.SIGCONT)
                result = stop(process)
                dropped = result["kernel_drops"]
                assert dropped is not None
                self.assertGreater(dropped, 0)
                self.assertEqual(result["packets"] + dropped, sent)

    def test_it_listens_on_the_port_it_is_given(self) -> None:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as probe:
            probe.bind(("127.0.0.1", 0))
            port = probe.getsockname()[1]
            taken = subprocess.run(
                [str(BINARY), str(port), "batched"],
                capture_output=True,
                timeout=10,
                check=False,
            )
            self.assertNotEqual(taken.returncode, 0)
        process, ready = start(str(port), "batched")
        self.assertEqual(ready["port"], port)
        stop(process)

    def test_it_ends_with_the_program_that_started_it(self) -> None:
        process, _ = start("0", "batched")
        assert process.stdin is not None and process.stdout is not None
        process.stdin.close()
        self.assertEqual(process.wait(timeout=10), 0)
        process.stdout.close()


if __name__ == "__main__":
    unittest.main()
