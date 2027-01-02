"""The frames that E1.31 takes, by what an E131Sender sends for them."""

from collections.abc import Callable

import numpy as np
import pytest
from numpy.typing import DTypeLike

from led_protocols import E131Sender, Frame
from led_protocols._sender import _whole_frame
from led_protocols.e131 import E131Destinations, E131Layout


def make_sender(layout: E131Layout) -> E131Sender:
    return E131Sender._test_sender(
        layout,
        E131Destinations.multicast(),
        source_name="test",
        mode="capture",
        sync_universe=63999,
    )


def pictures(sender: E131Sender) -> list[list[bytes]]:
    """The levels of each picture that went out, universe by universe."""
    sent: list[list[bytes]] = [[]]
    for packet, _ in sender._engine.captures():
        if len(packet) == 638:
            sent[-1].append(packet[126:])
        else:  # The sync packet ends a picture.
            sent.append([])
    assert sent.pop() == []
    return sent


def assert_refused(
    sender: E131Sender,
    frame: Frame,
    errors: tuple[type[Exception], ...] = (ValueError,),
) -> None:
    """The frame is refused, sends nothing, and leaves no trace in the next picture."""
    engine = sender._engine
    before = engine.captures(), engine.counters(), engine.committed_copy()
    with pytest.raises(errors):
        sender.send(frame)
    assert (engine.captures(), engine.counters(), engine.committed_copy()) == before
    sender._sender.send()
    *_, last, repeated = pictures(sender)
    assert repeated == last


def test_owned_atomic_conversion() -> None:
    sender = make_sender(E131Layout(1))
    sender.send(np.array([-0.9, 255.9, 1.9]))
    assert pictures(sender)[0][0][:3] == bytes([0, 255, 1])
    assert_refused(sender, np.array([0, 0, np.nan]))


@pytest.mark.parametrize("pixels", [1, 170, 171, 1000, 50000])
@pytest.mark.parametrize("size", [510, 512, 1])
@pytest.mark.parametrize("offset", [0, 1, 7, 510, 511, 513, 1027])
def test_every_wire_slot(pixels: int, size: int, offset: int) -> None:
    count = pixels * 3
    if (offset + count - 1) // size + 1 > 63999:
        with pytest.raises(ValueError):
            E131Layout(pixels, universe_size=size, start_channel=offset + 1)
        return
    layout = E131Layout(pixels, universe_size=size, start_channel=offset + 1)
    # Without a 0, so that a slot nobody wrote can't pass for one of the frame's.
    frame = (np.arange(count, dtype=np.uint32) % 255 + 1).astype(np.uint8)
    expected = [bytearray(512) for _ in layout.universes]
    for index, value in enumerate(frame):
        packet, slot = divmod(offset + index, size)
        expected[packet][slot] = value
    sender = make_sender(layout)
    sender.send(frame)
    assert pictures(sender) == [expected]


@pytest.mark.parametrize(
    "dtype",
    [
        np.bool_,
        np.int8,
        np.int16,
        np.int32,
        np.int64,
        np.uint8,
        np.uint16,
        np.uint32,
        np.uint64,
        np.float16,
        np.float32,
        np.float64,
        np.longdouble,
        ">f4",
        ">f8",
        ">i8",
    ],
)
@pytest.mark.parametrize("order", ["C", "F", "strided"])
def test_formats(dtype: DTypeLike, order: str) -> None:
    levels = [[0, 1, 1], [1, 0, 0]]
    frame = np.array(levels, dtype=dtype, order="F" if order == "F" else "C")
    if order == "strided":
        frame = np.repeat(frame, 2, axis=1)[:, ::2]
    sender = make_sender(E131Layout(2))
    sender.send(frame)
    assert pictures(sender)[0][0][:6] == bytes([0, 1, 1, 1, 0, 0])


@pytest.mark.parametrize("factory", [bytes, bytearray, memoryview])
def test_byte_buffers(factory: Callable[[bytes], Frame]) -> None:
    sender = make_sender(E131Layout(1))
    sender.send(factory(bytes([0, 128, 255])))
    assert pictures(sender)[0][0][:3] == bytes([0, 128, 255])


@pytest.mark.parametrize(
    "frame",
    [
        np.array([1j] * 3),
        np.array([object()] * 3),
        np.array(["1"] * 3),
        np.array([(1,)] * 3, dtype=[("x", "u1")]),
        memoryview(bytes(6))[::2],
        memoryview(np.array([1, 2, 3], dtype=np.int16)),
        bytes(2),
        bytes(4),
    ],
)
def test_rejected_inputs_atomic(frame: Frame) -> None:
    sender = make_sender(E131Layout(1))
    sender.send(bytes([93, 94, 95]))
    assert_refused(sender, frame, (ValueError, TypeError))


def test_released_view() -> None:
    frame = memoryview(b"abc")
    frame.release()
    with pytest.raises(ValueError):
        make_sender(E131Layout(1)).send(frame)


def test_a_sender_keeps_no_part_of_the_callers_frame() -> None:
    sender = make_sender(E131Layout(171))
    for dtype in (np.uint8, np.float32, np.float64):
        frame = np.full(513, 12, dtype=dtype)
        sender.send(frame)
        frame[:] = 99
        sender._sender.send()
    assert (
        pictures(sender) == [[b"\x0c" * 510 + bytes(2), b"\x0c" * 3 + bytes(509)]] * 6
    )


def test_common_inputs_pass_through() -> None:
    for frame in (
        b"abc",
        bytearray(b"abc"),
        memoryview(b"abc"),
        np.ones(3, dtype=np.uint8),
        np.ones(3, dtype=np.float32),
        np.ones(3, dtype=np.float64),
    ):
        assert _whole_frame(frame, 1, 3, rows=False) is frame


@pytest.mark.parametrize("dtype", [np.float32, np.float64])
def test_unaligned_numpy_buffer(dtype: DTypeLike) -> None:
    frame = np.ndarray((3,), dtype=dtype, buffer=bytearray(25), offset=1)
    frame[:] = [1.9, 255.9, -0.9]
    assert not frame.flags.aligned
    sender = make_sender(E131Layout(1))
    sender.send(frame)
    assert pictures(sender)[0][0][:3] == bytes([1, 255, 0])


def test_longdouble_late_invalid_leaves_the_picture() -> None:
    sender = make_sender(E131Layout(171))
    frame = np.full(513, 12, dtype=np.longdouble)
    sender.send(frame)
    frame[-1] = np.nan
    assert_refused(sender, frame)


def test_longdouble_buffer_identity_even_when_dtype_compares_as_float64(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Emulate the dtype-comparison alias present on macOS ARM/Windows even
    # when this host's longdouble is wider. Its actual buffer still exports g.
    frame = np.array([-0.9, 1.9, 255.9], dtype=np.longdouble)
    original_dtype = np.dtype
    extended = frame.dtype
    assert extended.char == "g" and memoryview(frame).format == "g"

    def comparable_dtype(name: str) -> np.dtype[np.generic]:
        return extended if name == "float64" else original_dtype(name)

    with monkeypatch.context() as context:
        context.setattr(np, "dtype", comparable_dtype)
        normalized = _whole_frame(frame, 1, 3, rows=False)
    assert memoryview(normalized).format == "d"
    sender = make_sender(E131Layout(1))
    sender.send(normalized)
    assert pictures(sender)[0][0][:3] == bytes([0, 1, 255])
