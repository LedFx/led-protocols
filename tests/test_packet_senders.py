"""Independent DDP and OPC wire oracle; no LedFx imports."""

import socket
import struct
import warnings
from ipaddress import IPv4Address
from typing import TypeAlias

import numpy as np
import pytest
from colors import captured

from led_protocols import DDPSender, OPCSender
from led_protocols._sender import Wire

Sender: TypeAlias = DDPSender | OPCSender


def numeric_oracle(frame: np.ndarray) -> bytes:
    """Integer math from original scalar precision, never float->uint8 casts."""
    return bytes(min(255, max(0, int(value))) for value in frame.flat)


def capture(cls: type[Sender], pixels: int) -> Sender:
    return captured(lambda: cls("127.0.0.1", pixels))


@pytest.mark.parametrize("pixels", [1, 479, 480, 481, 960, 961, 50000])
def test_ddp_wire(pixels: int) -> None:
    sender = captured(lambda: DDPSender("127.0.0.1", pixels, destination_id=249))
    frame = (np.arange(pixels * 3) % 256).astype(np.uint8)
    sender.send(frame)
    packets = [p for p, _ in sender._engine.captures()]
    assert len(packets) == (pixels * 3 + 1439) // 1440
    for i, packet in enumerate(packets):
        payload = frame.tobytes()[i * 1440 : (i + 1) * 1440]
        assert (
            packet
            == struct.pack(
                "!BBBBIH",
                0x41 if i == len(packets) - 1 else 0x40,
                2,
                11,
                249,
                i * 1440,
                len(payload),
            )
            + payload
        )
    sender.close()


def test_ddp_sequence_wrap() -> None:
    sender = capture(DDPSender, 1)
    for _ in range(32):
        sender.send(bytes(3))
    assert [p[1] for p, _ in sender._engine.captures()] == [
        i % 15 + 1 for i in range(1, 33)
    ]


@pytest.mark.parametrize("pixels", [1, 480, 1000, 21834])
def test_opc_wire(pixels: int) -> None:
    sender = captured(lambda: OPCSender("127.0.0.1", pixels, channel=247))
    frame = (np.arange(pixels * 3) % 256).astype(np.uint8).reshape(pixels, 3)
    sender.send(frame)
    assert (
        sender._engine.captures()[0][0]
        == bytes([247, 0]) + (pixels * 3).to_bytes(2, "big") + frame.tobytes()
    )


@pytest.mark.parametrize("cls", [DDPSender, OPCSender])
@pytest.mark.parametrize(
    "dtype", ["float32", "float64", ">f8", "int16", "uint64", "uint8"]
)
def test_levels_strides_and_alias(cls: type[Sender], dtype: str) -> None:
    if dtype == "uint64":
        frame = np.array([[2**64 - 257, 2**64 - 1, 256], [255, 511, 100]], dtype=dtype)
    elif dtype == "uint8":
        frame = np.array([[255, 255, 0], [255, 255, 100]], dtype=dtype)
    else:
        frame = np.array(
            [[-257.9, -1.9, 256.9], [255.9, 511.2, 100.8]], dtype="float64"
        ).astype(dtype)
    frame = np.repeat(frame, 2, axis=0)[::2, ::-1]
    original = frame.copy()
    sender = capture(cls, 2)
    expected = numeric_oracle(frame)
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        sender.send(frame)
    packet = sender._engine.captures()[0][0]
    assert packet[10 if cls is DDPSender else 4 :] == expected
    np.testing.assert_array_equal(frame, original)
    frame[:] = 0
    assert sender._engine.captures()[0][0] == packet


@pytest.mark.parametrize("cls", [DDPSender, OPCSender])
@pytest.mark.parametrize("dtype", ["float64", "float16", ">f8", "longdouble"])
def test_late_invalid_atomicity(cls: type[Sender], dtype: str) -> None:
    sender = capture(cls, 1000)
    frame = np.zeros((1000, 3), dtype=dtype)
    sender.send(frame)
    before = (
        sender._engine.captures(),
        sender._engine.counters(),
        sender._engine.committed_copy(),
    )
    frame[-1, -1] = float("nan")
    with pytest.raises(ValueError):
        sender.send(frame)
    assert (
        sender._engine.captures(),
        sender._engine.counters(),
        sender._engine.committed_copy(),
    ) == before
    frame[-1, -1] = 1
    sender.send(frame)
    if cls is DDPSender:
        assert sender._engine.captures()[-1][0][1] == 3


@pytest.mark.parametrize("cls", [DDPSender, OPCSender])
@pytest.mark.parametrize("host", ["127.0.0.1", IPv4Address("127.0.0.1")])
def test_bytes_and_loopback(cls: type[Sender], host: str | IPv4Address) -> None:
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as receiver:
        receiver.bind(("127.0.0.1", 0))
        receiver.settimeout(1)
        port = int(receiver.getsockname()[1])
        with cls(host, 2, port=port) as sender:
            sender.send(b"abcdef")
        packet, address = receiver.recvfrom(65535)
        assert packet.endswith(b"abcdef") and address[1] != port


def test_opc_limits_and_shape() -> None:
    with pytest.raises(ValueError):
        capture(OPCSender, 21835)
    sender = capture(OPCSender, 1)
    with pytest.raises(ValueError):
        sender.send(np.zeros(3))
    with pytest.raises(ValueError):
        sender.send(b"x")


@pytest.mark.parametrize("cls", [DDPSender, OPCSender])
@pytest.mark.parametrize("dtype", ["float32", "float64", "longdouble"])
def test_finite_boundaries(cls: type[Sender], dtype: str) -> None:
    frame = np.array(
        [
            [-1025.99, -256.99, -1.01],
            [-0.99, 255.99, 256.01],
            [1024.99, 1048575, -1048576],
        ],
        dtype=dtype,
    )
    sender = capture(cls, 3)
    expected = numeric_oracle(frame)
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        sender.send(frame)
    assert sender._engine.captures()[0][0][10 if cls is DDPSender else 4 :] == expected


@pytest.mark.parametrize("cls", [DDPSender, OPCSender])
def test_dtype_comparison_alias_uses_original_precision(cls: type[Sender]) -> None:
    frame = np.array([[1, 2, 3]], dtype=np.longdouble)
    sender = capture(cls, 1)
    sender.send(frame)
    assert sender._engine.captures()[0][0].endswith(b"\x01\x02\x03")
    frame[0, -1] = np.longdouble("nan")
    with pytest.raises(ValueError):
        sender.send(frame)
    assert len(sender._engine.captures()) == 1


@pytest.mark.parametrize("cls", [DDPSender, OPCSender])
@pytest.mark.parametrize("callback", ["export", "release"])
def test_native_exporter_reentrancy(cls: type[Sender], callback: str) -> None:
    import subprocess
    import sys

    if sys.version_info < (3, 12):
        pytest.skip("Python buffer exporters require Python 3.12")
    script = """
import sys
from led_protocols import DDPSender, OPCSender
from led_protocols._sender import Wire, _on_wire
cls = DDPSender if sys.argv[1] == 'ddp' else OPCSender
with _on_wire(Wire(mode='capture')):
    sender = cls('127.0.0.1', 1)
events = []
class Exporter:
    def __buffer__(self, flags):
        events.append('export')
        if sys.argv[2] == 'export': sender.send(bytes([4,5,6]))
        return memoryview(bytes([1,2,3]))
    def __release_buffer__(self, view):
        events.append('release')
        if sys.argv[2] == 'release': sender.send(bytes([7,8,9]))
sender._engine.send(Exporter())
assert events == ['export', 'release']
assert [p[-3] for p,_ in sender._engine.captures()] == ([4,1] if sys.argv[2] == 'export' else [1,7])
"""
    subprocess.run(
        [
            sys.executable,
            "-I",
            "-c",
            script,
            "ddp" if cls is DDPSender else "opc",
            callback,
        ],
        timeout=15,
        check=True,
    )


@pytest.mark.parametrize("cls", [DDPSender, OPCSender])
@pytest.mark.parametrize("backend", ["portable", "batched"])
@pytest.mark.parametrize("typed", [False, True], ids=["str", "typed"])
def test_routed_loopback_preserves_packet_boundaries(
    cls: type[Sender], backend: str, typed: bool
) -> None:
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as receiver:
        receiver.bind(("127.0.0.1", 0))
        receiver.settimeout(1)
        port = int(receiver.getsockname()[1])
        host = IPv4Address("192.0.2.1") if typed else "192.0.2.1"
        here = (IPv4Address("127.0.0.1"), port) if typed else f"127.0.0.1:{port}"
        sender = captured(
            lambda: cls(host, 481 if cls is DDPSender else 480),
            Wire(backend=backend, receiver=here),
        )
        sender.send(bytes([42]) * 3 * sender.pixel_count)
        packets = [
            receiver.recvfrom(65535)[0] for _ in range(2 if cls is DDPSender else 1)
        ]
        if cls is DDPSender:
            assert list(map(len, packets)) == [1450, 13]
            assert packets[0][0] == 0x40 and packets[1][0] == 0x41
        else:
            assert packets[0] == bytes([0, 0, 5, 160]) + bytes([42]) * 1440
        assert sender._engine.counters() == (len(packets), sum(map(len, packets)), 0)
        sender.close()


@pytest.mark.parametrize("cls", [DDPSender, OPCSender])
def test_byte_views_and_rejection(cls: type[Sender]) -> None:
    sender = capture(cls, 1)
    for frame in (bytearray([1, 2, 3]), memoryview(bytes([1, 2, 3]))):
        sender.send(frame)
    before = sender._engine.counters()
    with pytest.raises(ValueError):
        sender.send(memoryview(bytes(6))[::2])
    with pytest.raises(ValueError):
        sender.send(np.array([[1 + 2j, 3, 4]]))
    assert sender._engine.counters() == before


def test_settings_outside_their_range() -> None:
    for destination_id in (0, 256):
        with pytest.raises(ValueError, match="destination_id must be between 1 and"):
            DDPSender("127.0.0.1", 1, destination_id=destination_id)
    for channel in (-1, 256):
        with pytest.raises(ValueError, match="channel must be between 0 and 255"):
            OPCSender("127.0.0.1", 1, channel=channel)
    # The offset of a packet has 32 bits.
    with pytest.raises(ValueError, match="between 1 and 1431655765$"):
        DDPSender("127.0.0.1", 2**32 // 3 + 1)
    with pytest.raises(ValueError, match="between 1 and 1073741823$"):
        DDPSender("127.0.0.1", 2**30, white_mode="zero")


@pytest.mark.parametrize(
    "dtype", ["float16", "float32", "float64", ">f8", "longdouble"]
)
def test_ddp_normal_channel_numpy_parity(dtype: str) -> None:
    frame = np.array([0, 0.99, 1.01, 100.75, 254.99, 255], dtype=dtype)
    sender = capture(DDPSender, 2)
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        sender.send(frame)
        expected = frame.astype(np.uint8).tobytes()
    assert sender._engine.captures()[0][0][10:] == expected
