"""DMX USB Pro: what the encoder refuses, and the reader of the box's answers."""

from collections.abc import Callable

import numpy as np
import pytest
from busy_engine import assert_waits_without_the_gil
from hypothesis import given
from hypothesis import strategies as st
from reference.dmx_usb_pro.simulator import message

from led_protocols import ChannelsTaken, DmxUsbProEncoder
from led_protocols.dmx_usb_pro import (
    DmxUsbProAnswer,
    DmxUsbProLayout,
    DmxUsbProManufacturer,
    DmxUsbProReader,
    DmxUsbProSerialNumber,
    ask_parameters,
    set_parameters,
)


def test_nothing_goes_out_before_the_first_frame() -> None:
    encoder = DmxUsbProEncoder(ports=2)
    encoder.add(DmxUsbProLayout(pixel_count=1, pre_amble=b"\xff"))
    second = encoder.add(DmxUsbProLayout(pixel_count=1, port=2))
    assert encoder.encode() == b""
    second.fill(b"\1\2\3")
    assert encoder.encode()[1] == 101 and len(encoder.encode()) == 518


def test_lights_cannot_take_each_others_channels() -> None:
    encoder = DmxUsbProEncoder(ports=2)
    bar = DmxUsbProLayout(pixel_count=8, port=2, dmx_start_address=10)
    encoder.add(bar)
    encoder.add(DmxUsbProLayout(pixel_count=8, port=1, dmx_start_address=10))
    encoder.add(DmxUsbProLayout(pixel_count=3, port=2))
    with pytest.raises(ChannelsTaken) as taken:
        encoder.add(DmxUsbProLayout(pixel_count=1, port=2, dmx_start_address=33))
    assert taken.value.layout == bar and taken.value.universe == 2
    assert (taken.value.first, taken.value.last) == (10, 33)


def test_a_frame_that_is_refused_changes_nothing() -> None:
    encoder = DmxUsbProEncoder()
    part = encoder.add(DmxUsbProLayout(pixel_count=1))
    part.fill(b"\1\2\3")
    picture = encoder.encode()
    for level in (np.nan, np.inf, -np.inf):
        for dtype in ("float32", "float64", "float16"):
            with pytest.raises(ValueError):
                part.fill(np.array([[1, 2, level]], dtype=dtype))
    for frame in (b"\1\2", b"", bytes(6), np.zeros((2, 3)), np.zeros(3)):
        with pytest.raises(ValueError):
            part.fill(frame)
    assert encoder.encode() == picture


@pytest.mark.parametrize(
    "make",
    [
        lambda: DmxUsbProLayout(pixel_count=0),
        lambda: DmxUsbProLayout(pixel_count=1, port=0),
        lambda: DmxUsbProLayout(pixel_count=1, port=3),
        lambda: DmxUsbProLayout(pixel_count=1, dmx_start_address=0),
        lambda: DmxUsbProLayout(pixel_count=1, dmx_start_address=511),
        lambda: DmxUsbProLayout(pixel_count=1, pixels_per_device=-1),
        lambda: DmxUsbProLayout(pixel_count=1, post_amble=bytes(510)),
        lambda: DmxUsbProLayout(pixel_count=1, rgb_order="RGBW"),
        lambda: DmxUsbProLayout(pixel_count=1, white_mode="none"),
        lambda: DmxUsbProEncoder(ports=0),
        lambda: DmxUsbProEncoder(ports=3),
        lambda: DmxUsbProEncoder().add(DmxUsbProLayout(pixel_count=1, port=2)),
    ],
)
def test_settings_that_are_refused(make: Callable[[], object]) -> None:
    with pytest.raises(ValueError):
        make()


@pytest.mark.parametrize("call", ["fill", "encode", "blackout", "remove"])
def test_waiting_calls_release_the_gil(call: str) -> None:
    encoder = DmxUsbProEncoder()
    part = encoder.add(DmxUsbProLayout(pixel_count=1))
    calls: dict[str, Callable[[], object]] = {
        "fill": lambda: part.fill(b"\1\2\3"),
        "encode": encoder.encode,
        "blackout": encoder.blackout,
        "remove": part.remove,
    }
    assert_waits_without_the_gil(encoder._engine._test_hold_lock, calls[call])


ANSWER = message(10, b"\x67\x45\x23\x01")
# Without start and end bytes: with those, noise could be an answer.
PLAIN = st.binary(max_size=40).map(lambda data: bytes(byte % 0x7E for byte in data))


@given(
    st.lists(
        st.just(ANSWER)
        | PLAIN
        # Received DMX: a status, the start code and the channels.
        | PLAIN.map(lambda data: message(5, b"\0\0" + data))
        | st.integers(4, 8).map(lambda size: ANSWER[:size]),
        max_size=8,
    ),
    st.integers(1, 20),
)
def test_the_reader_finds_the_answers(stream: list[bytes], size: int) -> None:
    """Between noise, received DMX and answers that were cut, in pieces."""
    data = b"".join(stream)
    reader = DmxUsbProReader()
    found: list[DmxUsbProAnswer] = []
    for start in range(0, len(data), size):
        found += reader.feed(data[start : start + size])
    assert found == [DmxUsbProSerialNumber("01234567")] * stream.count(ANSWER)


@pytest.mark.parametrize(
    "answer",
    [
        message(3, bytes(4)),
        message(10, bytes(3)),
        message(10, bytes(5)),
        message(77, b"\x6b"),
        message(78),
        message(99, b"\2"),
        b"\x7e\x0a\x59\x02" + bytes(700),
    ],
)
def test_the_reader_skips_what_is_no_answer(answer: bytes) -> None:
    reader = DmxUsbProReader()
    assert reader.feed(answer) == []
    assert reader.feed(message(77, b"\x01\x00Caf\xff\0\0")) == [
        DmxUsbProManufacturer(1, "Caf\ufffd")
    ]


@pytest.mark.parametrize(
    "make",
    [
        lambda: ask_parameters(-1),
        lambda: ask_parameters(509),
        lambda: set_parameters(break_time=8, mark_after_break=1, rate=40),
        lambda: set_parameters(break_time=128, mark_after_break=1, rate=40),
        lambda: set_parameters(break_time=9, mark_after_break=0, rate=40),
        lambda: set_parameters(break_time=9, mark_after_break=128, rate=40),
        lambda: set_parameters(break_time=9, mark_after_break=1, rate=41),
        lambda: set_parameters(
            break_time=9, mark_after_break=1, rate=40, user_data=bytes(509)
        ),
    ],
)
def test_questions_that_are_refused(make: Callable[[], bytes]) -> None:
    with pytest.raises(ValueError):
        make()
