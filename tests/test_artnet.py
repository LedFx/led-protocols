"""ArtDmx layout and numeric receipts, decoded without production helpers."""

import struct
from ipaddress import IPv4Address

import numpy as np
import pytest
from busy_engine import SECONDS, assert_waits_without_the_gil
from colors import ORDERS, WHITE_MODES, WHITES, captured
from numpy.typing import NDArray

from led_protocols import ArtNetSender
from led_protocols._sender import ColorOrder, Wire


def sender(
    pixels: int = 3,
    *,
    port: int = 6454,
    universe: int = 254,
    universe_size: int = 510,
    even_packet_size: bool = True,
    start_channel: int = 1,
    pixels_per_device: int = 0,
    pre_amble: bytes = b"",
    post_amble: bytes = b"",
    color_order: ColorOrder = "RGB",
    white_mode: str = "None",
    broadcast: bool = False,
    sync: bool = False,
    mode: str = "capture",
    destination: str | IPv4Address = "127.0.0.1",
) -> ArtNetSender:
    return captured(
        lambda: ArtNetSender(
            destination,
            pixels,
            port=port,
            universe=universe,
            universe_size=universe_size,
            even_packet_size=even_packet_size,
            start_channel=start_channel,
            pixels_per_device=pixels_per_device,
            pre_amble=pre_amble,
            post_amble=post_amble,
            color_order=color_order,
            white_mode=WHITE_MODES[white_mode],
            broadcast=broadcast,
            sync=sync,
        ),
        Wire(mode=mode),
    )


def decode(packet: bytes) -> tuple[int, int, bytes]:
    assert packet[:12] == b"Art-Net\0\x00\x50\x00\x0e"
    assert packet[13] == 0
    address = struct.unpack("<H", packet[14:16])[0]
    length = struct.unpack(">H", packet[16:18])[0]
    assert length == len(packet) - 18
    return address, packet[12], packet[18:]


def reference(frame: NDArray[np.number], order: str, white: str) -> bytes:
    # Scalar arithmetic in the frame's own type, and only then bytes.
    result: list[int] = []
    for row in frame:
        rgb = [row["RGB".index(c)] for c in order]
        w = min(rgb)
        if white == "Accurate":
            with np.errstate(over="ignore"):
                rgb = [np.subtract(c, w, dtype=frame.dtype.type) for c in rgb]
        if white != "None":
            rgb.append(frame.dtype.type(0) if white == "Zero" else w)
        result += [min(255, max(0, int(c))) for c in rgb]
    return bytes(result)


@pytest.mark.parametrize("order", ORDERS)
@pytest.mark.parametrize("white", ["None", "Zero", "Brighter", "Accurate"])
@pytest.mark.parametrize(
    "dtype",
    [
        np.uint8,
        np.int8,
        np.uint16,
        np.int64,
        np.uint64,
        np.float16,
        np.float32,
        np.float64,
        np.longdouble,
    ],
)
def test_original_numeric_rgbw(
    order: ColorOrder, white: str, dtype: type[np.number]
) -> None:
    frame = np.array([[1, 9, 4], [127, 2, 17], [5, 3, 99]], dtype=dtype)
    if frame.dtype.kind == "f":
        frame += np.array(0.75, dtype=dtype)
        frame[0, 1] += np.array(0.5, dtype=dtype)
    s = sender(color_order=order, white_mode=white)
    s.send(frame)
    payload = decode(s._engine.captures()[0][0])[2]
    expected = reference(frame, order, white)
    assert payload == expected + bytes(510 - len(expected))


@pytest.mark.parametrize("size", [1, 2, 3, 5, 510, 511, 512])
@pytest.mark.parametrize("even", [False, True])
def test_logical_stride_separate_from_wire_padding(size: int, even: bool) -> None:
    frame = np.arange(9, dtype=np.uint8).reshape(3, 3)
    s = sender(universe_size=size, even_packet_size=even)
    s.send(frame)
    packets = [decode(p) for p, _ in s._engine.captures()]
    wire = max(2, size + (size % 2 if even else 0))
    for i, (address, sequence, payload) in enumerate(packets):
        assert (address, sequence) == (254 + i, 1)
        chunk = frame.tobytes()[i * size : (i + 1) * size]
        assert payload == chunk + bytes(wire - len(chunk))


def test_groups_offset_ambles_drop_incomplete_tail() -> None:
    frame = np.arange(15, dtype=np.uint8).reshape(5, 3)
    s = sender(
        5,
        universe_size=5,
        start_channel=4,
        pixels_per_device=2,
        pre_amble=b"\xff\xfe",
        post_amble=b"\xfd",
        white_mode="Zero",
    )
    s.send(frame)
    logical = b"\0" * 3
    for group in [frame[:2], frame[2:4]]:
        logical += b"\xff\xfe" + reference(group, "RGB", "Zero") + b"\xfd"
    packets = [decode(p)[2] for p, _ in s._engine.captures()]
    assert b"".join(p[:5] for p in packets) == logical + bytes((-len(logical)) % 5)
    assert all(p[5:] == b"\0" for p in packets)


def test_a_universe_counts_its_packets_from_1_to_255() -> None:
    s = sender(400)
    for _ in range(257):
        s.send(bytes(1200))
    s.close(blackout=True)
    receipts = [decode(p) for p, _ in s._engine.captures()]
    for universe in (254, 255, 256):
        numbers = [number for address, number, _ in receipts if address == universe]
        # 0 would say that the packet has no number.
        assert numbers == [*range(1, 256), 1, 2, 3, 4, 5]


def test_an_art_sync_follows_every_frame_and_the_blackout() -> None:
    s = sender(400, sync=True)
    s.send(bytes([5]) * 1200)
    s.send(bytes([6]) * 1200)
    s.close(blackout=True)
    packets = [p for p, _ in s._engine.captures()]
    assert {to for _, to in s._engine.captures()} == {"127.0.0.1:6454"}
    # ID, OpSync 0x5200 with the low byte first, version 14, Aux1 and Aux2.
    sync = b"Art-Net\0" + bytes([0x00, 0x52, 0, 14, 0, 0])
    assert packets[3::4] == [sync] * 5
    levels = [decode(p)[2][0] for i, p in enumerate(packets) if i % 4 != 3]
    assert levels == [5, 5, 5, 6, 6, 6, *[0] * 9]
    assert s._engine.counters() == (20, sum(map(len, packets)), 0)


@pytest.mark.parametrize("sync", [False, True])
def test_sync_changes_no_other_packet(sync: bool) -> None:
    s = sender(400, sync=sync)
    s.send(bytes(range(240)) * 5)
    without = sender(400)
    without.send(bytes(range(240)) * 5)
    data = [c for c in s._engine.captures() if len(c[0]) > 14]
    assert data == without._engine.captures()
    assert len(s._engine.captures()) - len(data) == int(sync)


def test_every_configured_universe_gets_a_blackout() -> None:
    s = sender(86, universe_size=1)
    s.send(np.ones((86, 3), dtype=np.uint8))
    s.close(blackout=True)
    receipts = [decode(p) for p, _ in s._engine.captures()]
    # Three times, as a packet can get lost.
    assert len(receipts) == 258 * 4
    assert all(x[2] == b"\0\0" for x in receipts[258:])
    for dark in (receipts[258 * i : 258 * (i + 1)] for i in (1, 2, 3)):
        assert [x[0] for x in dark] == [x[0] for x in receipts[:258]]
    s.close()
    with pytest.raises(RuntimeError, match="closed"):
        s.send(np.ones((86, 3), dtype=np.uint8))
    assert len(s._engine.captures()) == 258 * 4


@pytest.mark.parametrize("operation", ["send", "close"])
def test_contended_calls_release_gil(operation: str) -> None:
    s = sender(1)
    # The first send imports a module, which lets the GIL go for a moment.
    s.send(bytes(3))
    try:
        assert_waits_without_the_gil(
            s._engine._test_hold_lock,
            lambda: s.send(bytes(3)) if operation == "send" else s.close(),
        )
        assert s.closed == (operation == "close")
    finally:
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
from led_protocols import ArtNetSender
from led_protocols._sender import Wire, _on_wire
failure=sys.argv[1]
with _on_wire(Wire(mode='capture')):sender=ArtNetSender('127.0.0.1',1)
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
try:sender._part.send(Exporter())
except (ValueError,RuntimeError,BufferError):pass
else:raise AssertionError('invalid accepted')
assert events==['export','release'],events
"""
    subprocess.run(
        [sys.executable, "-I", "-c", script, failure], check=True, timeout=10
    )


@pytest.mark.parametrize("dtype", ["float16", "float32", "float64", "longdouble"])
@pytest.mark.parametrize("white", ["None", "Zero", "Brighter", "Accurate"])
def test_float_boundaries_and_atomic_invalid(dtype: str, white: str) -> None:
    s = sender(2, white_mode=white, pixels_per_device=1)
    frame = np.array([[-2.75, 257.25, 3.5], [0, 1, 255]], dtype=dtype)
    s.send(frame)
    expected = reference(frame, "RGB", white)
    assert decode(s._engine.captures()[0][0])[2].startswith(expected)
    before = s._engine.committed_copy()
    frame[1, 2] = float("nan")
    with pytest.raises(ValueError, match="a level is NaN"):
        s.send(frame)
    assert s._engine.committed_copy() == before
    assert len(s._engine.captures()) == 1


def test_nan_in_a_dropped_group_is_refused() -> None:
    s = sender(3, white_mode="Accurate", pixels_per_device=2)
    frame = np.zeros((3, 3), dtype=np.float32)
    frame[2, 2] = np.nan
    with pytest.raises(ValueError, match="a level is NaN"):
        s.send(frame)
    assert not s._engine.captures()


def test_bool_modes_and_integer_overflow() -> None:
    for white in WHITES:
        s = sender(1, white_mode=white)
        s.send(np.array([[True, False, True]]))
        assert decode(s._engine.captures()[0][0])[2][:3] == b"\x01\0\x01"
    for dtype in [np.int8, np.int16, np.int32, np.int64, np.uint64]:
        info = np.iinfo(dtype)
        frame = np.array([[info.min, info.max, 0]], dtype=dtype)
        s = sender(1, white_mode="Accurate")
        s.send(frame)
        # In Python's integers, as the difference may not fit the type.
        levels = [0, info.max - info.min, -info.min, info.min]
        sent = bytes(min(255, max(0, level)) for level in levels)
        assert decode(s._engine.captures()[0][0])[2][:4] == sent


@pytest.mark.parametrize("broadcast", [False, True])
@pytest.mark.parametrize("destination", ["127.0.0.1", IPv4Address("127.0.0.1")])
def test_owned_loopback_broadcast_option_and_no_traffic_after_close(
    broadcast: bool, destination: str | IPv4Address
) -> None:
    import socket

    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as receiver:
        receiver.bind(("127.0.0.1", 0))
        receiver.settimeout(1)
        s = sender(
            1,
            port=receiver.getsockname()[1],
            broadcast=broadcast,
            mode="socket",
            destination=destination,
        )
        assert s._engine._test_broadcast() == broadcast
        s.send(b"abc")
        assert decode(receiver.recvfrom(65535)[0])[2][:3] == b"abc"
        s.close()
        with pytest.raises(RuntimeError, match="closed"):
            s.send(b"abc")
        receiver.settimeout(0.02)
        with pytest.raises(socket.timeout):
            receiver.recvfrom(65535)


@pytest.mark.parametrize("dtype", ["<f4", ">f4", "<f8", ">f8", "float16", "longdouble"])
def test_fractional_rounding_endian_stride_and_snapshot(dtype: str) -> None:
    frame = np.array([[1.875, 2.125, 3.75], [127.9375, 255.9375, -0.0625]], dtype=dtype)
    expected = reference(frame, "BGR", "Accurate")
    s = sender(2, color_order="BGR", white_mode="Accurate")
    noncontiguous = np.zeros((2, 6), dtype=dtype)
    noncontiguous[:, ::2] = frame
    s.send(noncontiguous[:, ::2])
    assert decode(s._engine.captures()[0][0])[2].startswith(expected)
    noncontiguous.fill(0)
    assert decode(s._engine.committed_copy()[0])[2].startswith(expected)


@pytest.mark.parametrize("group", [0, 100, 10**100])
def test_default_or_oversized_group_uses_all_pixels(group: int) -> None:
    s = sender(3, pixels_per_device=group, pre_amble=b"x", post_amble=b"y")
    s.send(bytes(range(9)))
    assert decode(s._engine.captures()[0][0])[2].startswith(
        b"x" + bytes(range(9)) + b"y"
    )


def test_direct_engine_checks_type_and_size() -> None:
    s = sender(1)
    for frame in (bytes(2), bytes(4), np.zeros(2, "f4"), np.zeros(3, "i2")):
        with pytest.raises((ValueError, BufferError)):
            s._part.send(frame)
    assert not s._engine.captures()


def test_concurrent_send_close_orders_blackout_after_any_accepted_frame() -> None:
    import threading
    from concurrent.futures import ThreadPoolExecutor

    from led_protocols import _native

    s = sender(3, universe_size=2, pre_amble=b"x", post_amble=b"y")
    gate = _native._TestLockGate()
    attempted_send, attempted_close = threading.Event(), threading.Event()

    def send() -> None:
        attempted_send.set()
        try:
            s.send(bytes([7]) * 9)
        except RuntimeError:
            assert s.closed

    def close() -> None:
        attempted_close.set()
        s.close(blackout=True)

    with ThreadPoolExecutor(max_workers=3) as pool:
        holder = pool.submit(s._engine._test_hold_lock, gate)
        gate.wait_entered()
        sending, closing = pool.submit(send), pool.submit(close)
        try:
            assert attempted_send.wait(SECONDS) and attempted_close.wait(SECONDS)
        finally:
            gate.release()
        holder.result(timeout=SECONDS)
        sending.result(timeout=SECONDS)
        closing.result(timeout=SECONDS)
    assert s.closed and not gate.timed_out
    payloads = [decode(p)[2] for p, _ in s._engine.captures()]
    assert len(payloads) in (18, 24)
    assert payloads[-18:] == [b"\0\0"] * 18
    if len(payloads) == 24:
        assert b"".join(payloads[:6]) == b"x" + bytes([7]) * 9 + b"y\0"


@pytest.mark.parametrize(
    "size,even",
    [(1, False), (1, True), (2, True), (3, False), (3, True), (510, True), (512, True)],
)
def test_small_layouts_have_drained_exact_loopback_receipts(
    size: int, even: bool
) -> None:
    import socket

    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as receiver:
        receiver.bind(("127.0.0.1", 0))
        receiver.settimeout(1)
        s = sender(
            3,
            port=receiver.getsockname()[1],
            universe_size=size,
            even_packet_size=even,
            mode="socket",
        )
        frame = bytes(range(1, 10))
        s.send(frame)
        count = (len(frame) + size - 1) // size
        wire = max(2, size + (size % 2 if even else 0))
        for index in range(count):
            address, sequence, payload = decode(receiver.recvfrom(65535)[0])
            assert (address, sequence) == (254 + index, 1)
            chunk = frame[index * size : (index + 1) * size]
            assert payload == chunk + bytes(wire - len(chunk))
        s.close()
        receiver.settimeout(0.02)
        with pytest.raises(socket.timeout):
            receiver.recvfrom(65535)


@pytest.mark.parametrize("dtype", ["float32", "float64"])
def test_every_invalid_lane_including_vector_tail_rejects_atomically(
    dtype: str,
) -> None:
    s = sender(19, white_mode="Accurate", color_order="GBR")
    data = np.ones((19, 3), dtype=dtype)
    s.send(data)
    committed = s._engine.committed_copy()
    for channel in range(data.size):
        data.ravel()[channel] = np.nan
        with pytest.raises(ValueError, match="a level is NaN"):
            s.send(data)
        data.ravel()[channel] = 1
        assert s._engine.committed_copy() == committed
        assert len(s._engine.captures()) == 1
