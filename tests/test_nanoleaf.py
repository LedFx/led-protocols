"""Nanoleaf official version-1/2 fixtures, atomic validation and UDP ownership."""

import socket
from ipaddress import IPv4Address

import numpy as np
import pytest
from colors import captured

from led_protocols import NanoleafSender


def sender(version: int, ids: tuple[int, ...]) -> NanoleafSender:
    return captured(lambda: NanoleafSender("127.0.0.1", ids, version=version))


@pytest.mark.parametrize(
    ("version", "expected"),
    [
        (1, "020701112233000109014455660001"),
        (2, "000200071122330000000009445566000000"),
    ],
)
def test_independent_official_layout(version: int, expected: str) -> None:
    s = sender(version, (7, 9))
    s.send(np.array([[17, 34, 51], [68, 85, 102]], dtype=np.uint8))
    assert s._engine.captures()[0][0] == bytes.fromhex(expected)
    s.close()


def test_clipping_avoids_platform_dependent_int_overflow() -> None:
    s = sender(2, (23,))
    s.send(np.array([[-1e300, 255.9, 1e300]]))
    assert s._engine.captures()[0][0] == bytes.fromhex("0001001700ffff000000")
    before = s._engine.committed_copy()
    for frame in (
        np.array([[1, 2, np.nan]]),
        np.zeros((2, 3)),
    ):
        with pytest.raises(ValueError):
            s.send(frame)
        assert s._engine.committed_copy() == before
        assert len(s._engine.captures()) == 1
    s.close()


@pytest.mark.parametrize(
    ("version", "ids"),
    [
        (1, (256,)),
        (1, (-1,)),
        (1, tuple(range(256))),
        (2, (65536,)),
        (2, tuple(range(8189))),
        (2, (1, 1)),
        (2, ()),
    ],
)
def test_invalid_metadata_rejected_before_transport(
    version: int, ids: tuple[int, ...]
) -> None:
    with pytest.raises(ValueError):
        sender(version, ids)
    with pytest.raises(TypeError):
        sender(version, list(ids))  # type: ignore[arg-type]


def test_a_sender_is_for_a_canvas_or_newer_unless_told() -> None:
    light = captured(lambda: NanoleafSender("192.0.2.10", (300, 7)))
    light.send(bytes([1, 2, 3, 4, 5, 6]))
    packet = bytes.fromhex("0002 012c 010203 000000 0007 040506 000000")
    assert light._engine.captures() == [(packet, "192.0.2.10:60222")]


@pytest.mark.parametrize("version", [0, 3, True, "2"])
def test_there_are_two_versions(version: object) -> None:
    with pytest.raises((TypeError, ValueError), match="version must be"):
        NanoleafSender("192.0.2.10", (1,), version=version)  # type: ignore[arg-type]


@pytest.mark.parametrize(
    ("version", "count", "size"), [(1, 255, 1786), (2, 8188, 65506)]
)
def test_full_datagram_boundary_without_ip_fragment_delivery(
    version: int, count: int, size: int
) -> None:
    s = sender(version, tuple(range(count)))
    s.send(bytes(count * 3))
    assert len(s._engine.captures()[0][0]) == size
    s.close()


@pytest.mark.parametrize("destination", ["127.0.0.1", IPv4Address("127.0.0.1")])
def test_actual_loopback_delivery_and_close(destination: str | IPv4Address) -> None:
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as receiver:
        receiver.bind(("127.0.0.1", 0))
        receiver.settimeout(1)
        port = receiver.getsockname()[1]
        s = NanoleafSender(destination, (42,), port=port, version=1)
        s.send(np.array([[1, 2, 3]], dtype=np.uint8))
        assert receiver.recv(128) == bytes.fromhex("012a010102030001")
        s.close()
        s.close()
        assert s.closed
        with pytest.raises(RuntimeError):
            s.send(bytes(3))


@pytest.mark.parametrize("dtype", [np.float16, np.longdouble])
def test_rare_clamp_truncates_in_original_precision(dtype: type[np.floating]) -> None:
    s = sender(2, (7,))
    frame = np.array(
        [[np.nextafter(dtype(2), dtype(0)), dtype(-1024), dtype(1024)]], dtype=dtype
    )
    s.send(frame)
    assert s._engine.captures()[0][0] == bytes.fromhex("000100070100ff000000")
    s.close()


@pytest.mark.parametrize("failure", ["size", "numeric", "closed"])
def test_reentrant_exporter_cleanup(failure: str) -> None:
    import subprocess
    import sys

    if sys.version_info < (3, 12):
        pytest.skip("PEP688 requires Python3.12")
    script = """
import sys
from array import array
from led_protocols import NanoleafSender
from led_protocols._sender import Wire,_on_wire
failure=sys.argv[1]
with _on_wire(Wire(mode="capture")):sender=NanoleafSender("127.0.0.1",(7,))
events=[]
if failure=='closed':sender.close()
class Exporter:
    def __buffer__(self, flags):
        assert sender._engine.closed == (failure=='closed')
        events.append('export')
        return memoryview(array('d',[1,2,float('nan')]) if failure=='numeric' else bytes(2))
    def __release_buffer__(self, view):
        sender._engine.counters()
        events.append('release')
try:sender._engine.send(Exporter())
except (ValueError,RuntimeError,BufferError):pass
else:raise AssertionError('invalid accepted')
assert events==['export','release'],events
"""
    subprocess.run(
        [sys.executable, "-I", "-c", script, failure], check=True, timeout=10
    )
