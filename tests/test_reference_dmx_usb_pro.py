"""What lights on a DMX USB Pro show, and what the box answers."""

from itertools import pairwise

import numpy as np
import pytest
from colors import DTYPES, ORDERS, WHITE_MODES, WHITES, frame_of, shown
from hypothesis import given
from hypothesis import strategies as st
from numpy.typing import NDArray
from reference.dmx_usb_pro.record import BOXES, Recording, recordings
from reference.dmx_usb_pro.simulator import DmxUsbPro, Fixture, message

from led_protocols import DmxUsbProEncoder
from led_protocols.dmx_usb_pro import (
    DmxUsbProAnswer,
    DmxUsbProDevice,
    DmxUsbProLayout,
    DmxUsbProManufacturer,
    DmxUsbProParameters,
    DmxUsbProReader,
    DmxUsbProSerialNumber,
    ask_device,
    ask_manufacturer,
    ask_parameters,
    ask_serial_number,
    set_parameters,
)

RECORDINGS = recordings()


def universe(*levels: int) -> bytes:
    """A whole universe with these levels first, for label 6."""
    return message(6, bytes((0, *levels)).ljust(513, b"\0"))


def recorded(program: str, box: str, *action: str) -> Recording:
    return next(
        r
        for r in RECORDINGS
        if (r.program, r.box, r.action) == (program, box, list(action))
    )


def sent(recording: Recording) -> list[bytes]:
    return [bytes.fromhex(request) for request, _ in recording.exchange]


# The simulated box, against its documents and the programs that were recorded.


@pytest.mark.parametrize(
    "recording", RECORDINGS, ids=lambda r: f"{r.program}-{r.box}-{'-'.join(r.action)}"
)
def test_the_box_answers_as_the_programs_understood(recording: Recording) -> None:
    box = BOXES[recording.box]()
    for request, answer in recording.exchange:
        box.receive(bytes.fromhex(request))
        assert box.answers().hex() == answer


def test_the_programs_recognised_the_boxes() -> None:
    for program in ("ola", "qlcplus"):
        found = recorded(program, "ultradmx_pro", "detect").found
        assert (
            int(found["esta_id"]) == 0x6A6B and found["manufacturer"] == "DMXking.com"
        )
        assert found["device_id"] == "2" and found["device"] == "ultraDMX Pro"
    found = recorded("ola", "enttec", "detect").found
    assert found["firmware"] == "1.44" and int(found["serial"]) == 0x01234567
    assert recorded("ola", "enttec", "parameters", "10", "2", "30").found == {
        "status": "1",
        "break_time": "10",
        "mark_after_break": "2",
        "rate": "30",
    }


def test_the_lights_show_what_the_programs_sent() -> None:
    leds = [tuple((5 + i * 7) % 256 for i in range(n, n + 3)) for n in range(0, 24, 3)]
    for program, action in (
        ("ola", ("frame", "24", "5")),
        ("ola", ("frame", "512", "5")),
        ("qlcplus", ("frame", "512", "5")),
        ("qlcplus", ("eurolite", "512", "5")),
    ):
        box = BOXES["enttec"]()
        box.receive(b"".join(sent(recorded(program, "enttec", *action))))
        assert box.leds == leds and not box.refused
    for program in ("ola", "qlcplus"):
        box = BOXES["ultradmx_pro"]()
        box.receive(
            b"".join(sent(recorded(program, "ultradmx_pro", "two_frames", "512", "5")))
        )
        assert box.leds == leds + [tuple(level + 1 for level in led) for led in leds]
        assert not box.refused


def test_the_box_refuses_a_universe_below_24_channels() -> None:
    """OLA sends such a one, although Enttec's document has 25 bytes as the least."""
    box = BOXES["enttec"]()
    box.receive(sent(recorded("ola", "enttec", "frame", "3", "5"))[0])
    assert box.refused == ["label 6: 4 bytes of data"] and box.sending == [False]


@given(st.data())
def test_the_pieces_do_not_matter(data: st.DataObject) -> None:
    recording = data.draw(st.sampled_from(RECORDINGS))
    noise = data.draw(st.binary(max_size=8))
    stream = noise + b"".join(sent(recording))
    whole, pieces = BOXES[recording.box](), BOXES[recording.box]()
    whole.receive(stream)
    cuts = data.draw(st.lists(st.integers(0, len(stream)), max_size=20))
    for start, end in pairwise([0, *sorted(cuts), len(stream)]):
        pieces.receive(stream[start:end])
    assert pieces.answers() == whole.answers()
    assert pieces.leds == whole.leds and pieces.refused == whole.refused


@pytest.mark.parametrize(
    ("broken", "reason"),
    [
        (universe(9)[:-1] + b"\0", "label 6: no end byte after the data"),
        (b"\x7e\x06\x59\x02", "601 bytes of data: the most is 600"),
        (b"\xe7\x00\x06", "bytes outside of a message"),
        (message(6, bytes(24)), "label 6: 24 bytes of data"),
        (message(6, bytes(514)), "label 6: 514 bytes of data"),
        (message(77), "label 77 is not supported"),
        (message(100, bytes(513)), "label 100 is not supported"),
        (message(3), "label 3: 0 bytes of data"),
        (message(3, b"\xfd\x01"), "label 3: 509 bytes of user configuration"),
    ],
)
def test_the_box_refuses_and_goes_on(broken: bytes, reason: str) -> None:
    box = DmxUsbPro(Fixture(1, "RGB"))
    box.receive(universe(1, 2, 3) + broken)
    box.run(1)
    assert box.refused == [reason] and box.leds == [(1, 2, 3)] and box.sending == [True]
    box.receive(universe(4, 5, 6))
    box.run(0.025)
    assert box.leds == [(4, 5, 6)] and box.answers() == b""


def test_the_box_finds_the_next_message_after_a_lost_byte() -> None:
    box = DmxUsbPro(Fixture(1, "RGB"))
    box.receive(universe(1, 2, 3)[:-9] + universe(4, 5, 6) + universe(7, 8, 9))
    assert box.leds == [(7, 8, 9)] and box.refused[0].endswith(
        "no end byte after the data"
    )


@pytest.mark.parametrize("rate", [1, 25, 40])
def test_the_box_repeats_the_last_picture_by_itself(rate: int) -> None:
    box = DmxUsbPro(Fixture(1, "RGB"), rate=rate)
    box.receive(universe(1, 2, 3))
    box.run(9.99)
    assert len(box.ports[0].sent_at) == 10 * rate


def test_without_a_rate_the_size_of_the_universe_sets_it() -> None:
    """Break and mark of 10.67 microseconds each, and 44 for each byte."""
    box = DmxUsbPro(rate=0)
    box.receive(universe())
    box.run(1)
    assert len(box.ports[0].sent_at) == 1 + int(1e6 / (10 * 10.67 + 513 * 44))
    small = DmxUsbPro(rate=0)
    small.receive(message(6, bytes(25)))
    small.run(1)
    assert len(small.ports[0].sent_at) == 1 + int(1e6 / (10 * 10.67 + 25 * 44))


@pytest.mark.parametrize(
    ("request_", "goes_on"),
    [
        (message(3, b"\0\0"), True),
        (message(4, b"\0\0\x09\x01\x28"), False),
        (message(8, b"\0"), False),
        (message(10), False),
    ],
)
def test_which_requests_end_the_output(request_: bytes, goes_on: bool) -> None:
    box = DmxUsbPro(Fixture(1, "RGB"))
    box.receive(universe(1, 2, 3) + request_)
    assert box.sending == [goes_on] and not box.refused


@pytest.mark.parametrize(
    "setting", [(8, 1, 40), (128, 1, 40), (9, 0, 40), (9, 128, 40), (9, 1, 41)]
)
def test_the_box_keeps_its_settings_in_their_ranges(
    setting: tuple[int, int, int],
) -> None:
    box = DmxUsbPro()
    box.receive(message(4, bytes((0, 0, *setting))) + message(3, b"\0\0"))
    assert len(box.refused) == 1
    assert box.answers() == message(3, bytes((44, 1, 9, 1, 40)))


def test_lights_take_only_levels() -> None:
    """Another start code than 0 is for other things, such as text."""
    box = DmxUsbPro(Fixture(1, "RGB"))
    box.receive(universe(1, 2, 3) + message(6, b"\x17" + bytes(512)))
    box.run(1)
    assert box.leds == [(1, 2, 3)]


def test_label_6_goes_to_both_ports_of_an_ultradmx_pro() -> None:
    box = BOXES["ultradmx_pro"]()
    box.receive(universe(1, 2, 3))
    assert box.leds[0] == box.leds[8] == (1, 2, 3)


# The encoder, through the box and its lights.

NAMES = {mode: name for name, mode in WHITE_MODES.items()}
Leds = list[tuple[int, ...]]


def chart_of(layout: DmxUsbProLayout) -> str:
    """The channels of a light for which this layout is right."""
    group = layout.pixels_per_device
    if not 0 < group <= layout.pixel_count:
        group = layout.pixel_count
    led = layout.color_order + ("" if layout.white_mode is None else "W")
    device = "." * len(layout.pre_amble) + led * group + "." * len(layout.post_amble)
    return device * (layout.pixel_count // group)


def light_of(layout: DmxUsbProLayout) -> Fixture:
    return Fixture(layout.start_channel, chart_of(layout))


def lit(layout: DmxUsbProLayout, frame: NDArray[np.generic]) -> Leds:
    """What the light has to show. LEDs of an incomplete last group aren't there."""
    leds = shown(frame, white=NAMES[layout.white_mode])
    channels = 3 if layout.white_mode is None else 4
    return [led[:channels] for led in leds][: len(light_of(layout).leds)]


@pytest.mark.parametrize(("white", "most"), [("None", 170), ("Accurate", 128)])
def test_lights_of_every_size(white: str, most: int) -> None:
    for count in range(1, most + 1):
        layout = DmxUsbProLayout(pixel_count=count, white_mode=WHITE_MODES[white])
        encoder, box = DmxUsbProEncoder(), DmxUsbPro(light_of(layout))
        frame = frame_of(count, "uint8", count)
        encoder.add(layout).fill(frame.tobytes())
        picture = encoder.encode()
        assert len(picture) == 518
        box.receive(picture)
        assert box.leds == lit(layout, frame) and not box.refused
    with pytest.raises(ValueError, match="512 channels"):
        DmxUsbProLayout(pixel_count=most + 1, white_mode=WHITE_MODES[white])


@pytest.mark.parametrize("dtype", [*DTYPES, "bool", "uint64", ">f4"])
@pytest.mark.parametrize("white", WHITES)
def test_orders_whites_and_dtypes(white: str, dtype: str) -> None:
    bits: NDArray[np.generic] = np.array([[True, False, True], [True, True, True]] * 4)
    frame = bits[:7] if dtype == "bool" else frame_of(7, "float64").astype(dtype)
    for order in ORDERS:
        layout = DmxUsbProLayout(
            pixel_count=7, color_order=order, white_mode=WHITE_MODES[white]
        )
        encoder, box = DmxUsbProEncoder(), DmxUsbPro(light_of(layout))
        encoder.add(layout).fill(frame)
        box.receive(encoder.encode())
        assert box.leds == lit(layout, frame)


@st.composite
def lights(draw: st.DrawFn, ports: int) -> list[DmxUsbProLayout]:
    """Lights that fit one after the other on the lines of a box."""
    found: list[DmxUsbProLayout] = []
    for port in range(1, ports + 1):
        address = draw(st.integers(1, 100))
        for _ in range(draw(st.integers(0, 4))):
            layout = DmxUsbProLayout(
                pixel_count=draw(st.integers(1, 30)),
                port=port,
                start_channel=address,
                pixels_per_device=draw(st.integers(0, 31)),
                # Few enough that even the last of four lights is within the 512.
                pre_amble=draw(st.binary(max_size=1)),
                post_amble=draw(st.binary(max_size=1)),
                color_order=draw(st.sampled_from(ORDERS)),
                white_mode=draw(st.sampled_from(list(WHITE_MODES.values()))),
            )
            end = address + len(chart_of(layout))
            found.append(layout)
            address = end + draw(st.integers(0, 5))
            if address > 300:
                break
    return found


@given(st.data())
def test_lights_that_share_a_box(data: st.DataObject) -> None:
    ports = data.draw(st.integers(1, 2))
    layouts = data.draw(lights(ports))
    encoder = DmxUsbProEncoder(ports=ports)
    on_port = [[light_of(x) for x in layouts if x.port == p + 1] for p in range(2)]
    box = DmxUsbPro(*on_port[0], second_port=tuple(on_port[1]) if ports == 2 else None)
    fixtures = [light for lights in on_port for light in lights]
    parts = [encoder.add(layout) for layout in layouts]
    showing: list[Leds] = [
        [(0,) * len(led) for led in light.leds] for light in fixtures
    ]
    ambles = [[0] * len(light.other_channels) for light in fixtures]
    steps = st.lists(st.integers(0, max(len(parts) - 1, 0)), max_size=6)
    for start, index in enumerate(data.draw(steps) if parts else []):
        layout = layouts[index]
        frame = frame_of(layout.pixel_count, "uint8", start)
        parts[index].fill(frame)
        showing[index] = lit(layout, frame)
        devices = len(fixtures[index].other_channels) // max(
            1, len(layout.pre_amble + layout.post_amble)
        )
        ambles[index] = list((layout.pre_amble + layout.post_amble) * devices)
        box.receive(encoder.encode())
        box.run(0.025)
        assert [light.leds for light in fixtures] == showing
        assert [light.other_channels for light in fixtures] == ambles
    box.receive(encoder.blackout())
    box.run(0.025)
    assert not any(level for led in box.leds for level in led)
    assert not any(level for light in fixtures for level in light.other_channels)
    assert not box.refused


def test_the_same_bytes_as_ola_and_qlcplus() -> None:
    levels = bytes((5 + i * 7) % 256 for i in range(510))
    last = [(5 + i * 7) % 256 for i in (510, 511)]
    encoder = DmxUsbProEncoder()
    # 170 LEDs leave two channels, which a program for desks fills as well.
    encoder.add(DmxUsbProLayout(pixel_count=170, post_amble=bytes(last))).fill(levels)
    for program, action in (
        ("ola", "frame"),
        ("qlcplus", "frame"),
        ("qlcplus", "eurolite"),
    ):
        assert (
            encoder.encode()
            == sent(recorded(program, "enttec", action, "512", "5"))[-1]
        )
    two = DmxUsbProEncoder(ports=2)
    for port in (1, 2):
        ambles = bytes((level + port - 1) % 256 for level in last)
        layout = DmxUsbProLayout(pixel_count=170, port=port, post_amble=ambles)
        two.add(layout).fill(bytes((level + port - 1) % 256 for level in levels))
    for program in ("ola", "qlcplus"):
        both = sent(recorded(program, "ultradmx_pro", "two_frames", "512", "5"))[-2:]
        assert two.encode() == b"".join(both)


def test_a_light_that_goes_is_dark_and_the_others_stay() -> None:
    encoder = DmxUsbProEncoder(ports=2)
    box = DmxUsbPro(
        Fixture(1, "RGB"), Fixture(4, "RGB"), second_port=(Fixture(1, "RGB"),)
    )
    parts = [
        encoder.add(DmxUsbProLayout(pixel_count=1, port=port, start_channel=first))
        for port, first in ((1, 1), (1, 4), (2, 1))
    ]
    for part in parts:
        part.fill(b"\1\2\3")
    box.receive(encoder.encode())
    assert box.leds == [(1, 2, 3)] * 3
    parts[0].remove()
    parts[2].remove()
    parts[2].remove()
    box.receive(encoder.encode())
    box.run(0.025)
    assert box.leds == [(0, 0, 0), (1, 2, 3), (0, 0, 0)]
    # The box repeats the dark picture of port 2 by itself.
    assert len(encoder.encode()) == 518
    with pytest.raises(RuntimeError, match="removed"):
        parts[0].fill(b"\1\2\3")
    encoder.add(DmxUsbProLayout(pixel_count=1)).fill(b"\7\7\7")
    box.receive(encoder.encode())
    box.run(0.025)
    assert box.leds == [(7, 7, 7), (1, 2, 3), (0, 0, 0)]


def test_the_lights_stay_dark_although_the_box_repeats() -> None:
    """Without blackout() they would go on: nothing tells the box that a program ended."""
    encoder, box = DmxUsbProEncoder(), DmxUsbPro(Fixture(1, ".RGB"))
    part = encoder.add(DmxUsbProLayout(pixel_count=1, pre_amble=b"\xff"))
    part.fill(b"\1\2\3")
    box.receive(encoder.encode())
    box.run(60)
    assert box.leds == [(1, 2, 3)]
    box.receive(encoder.blackout())
    box.run(60)
    assert box.leds == [(0, 0, 0)] and box.ports[0].lights[0].other_channels == [0]
    # A program that goes on has its picture again.
    box.receive(encoder.encode())
    box.run(0.025)
    assert box.leds == [(1, 2, 3)] and box.ports[0].lights[0].other_channels == [255]


def test_levels_outside_of_a_byte_clamp() -> None:
    encoder, box = DmxUsbProEncoder(), DmxUsbPro(Fixture(1, "RGB"))
    part = encoder.add(DmxUsbProLayout(pixel_count=1))
    for dtype in ("float32", "float64", "float16", "int16"):
        part.fill(np.array([[-5, 300, 255]], dtype=dtype))
        box.receive(encoder.encode())
        box.run(0.025)
        assert box.leds == [(0, 255, 255)]
        part.fill(bytes(3))


# The questions to the box, and its answers.


def ask(box: DmxUsbPro, *questions: bytes) -> list[DmxUsbProAnswer]:
    box.receive(b"".join(questions))
    return DmxUsbProReader().feed(box.answers())


def test_the_questions_are_those_of_ola_and_qlcplus() -> None:
    questions = [
        ask_manufacturer(),
        ask_device(),
        ask_serial_number(),
        ask_parameters(),
    ]
    assert sent(recorded("ola", "ultradmx_pro", "detect")) == questions
    assert sent(recorded("qlcplus", "ultradmx_pro", "detect"))[:2] == questions[:2]
    assert sent(recorded("ola", "enttec", "parameters", "10", "2", "30")) == [
        set_parameters(break_time=10, mark_after_break=2, rate=30),
        ask_parameters(),
    ]


def test_the_boxes_say_what_they_are() -> None:
    questions = (
        ask_manufacturer(),
        ask_device(),
        ask_serial_number(),
        ask_parameters(),
    )
    number = DmxUsbProSerialNumber("01234567")
    parameters = DmxUsbProParameters(
        firmware=(1, 44), break_time=9, mark_after_break=1, rate=40
    )
    assert ask(BOXES["ultradmx_pro"](), *questions) == [
        DmxUsbProManufacturer(0x6A6B, "DMXking.com"),
        DmxUsbProDevice(2, "ultraDMX Pro"),
        number,
        parameters,
    ]
    # Enttec's own box doesn't know the first two.
    assert ask(BOXES["enttec"](), *questions) == [number, parameters]
    assert ask(DmxUsbPro(), ask_serial_number()) == [DmxUsbProSerialNumber(None)]


def test_the_box_takes_another_rate() -> None:
    box = DmxUsbPro(Fixture(1, "RGB"))
    rate = set_parameters(
        break_time=20, mark_after_break=3, rate=10, user_data=b"LedFx"
    )
    assert ask(box, rate, ask_parameters(5)) == [
        DmxUsbProParameters(
            firmware=(1, 44),
            break_time=20,
            mark_after_break=3,
            rate=10,
            user_data=b"LedFx",
        )
    ]
    encoder = DmxUsbProEncoder()
    encoder.add(DmxUsbProLayout(pixel_count=1)).fill(b"\1\2\3")
    box.receive(encoder.encode())
    box.run(0.99)
    assert len(box.ports[0].sent_at) == 10 and not box.refused


def test_a_question_within_a_show_ends_the_output_until_the_next_picture() -> None:
    encoder, box = DmxUsbProEncoder(), DmxUsbPro(Fixture(1, "RGB"))
    encoder.add(DmxUsbProLayout(pixel_count=1)).fill(b"\1\2\3")
    box.receive(encoder.encode() + ask_parameters())
    assert box.sending == [True]
    box.receive(ask_serial_number())
    assert box.sending == [False]
    box.receive(encoder.encode())
    assert box.sending == [True]
