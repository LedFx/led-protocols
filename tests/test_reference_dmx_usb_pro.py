"""What lights on a DMX USB Pro show, and what the box answers."""

import pytest
from hypothesis import given
from hypothesis import strategies as st
from reference.dmx_usb_pro.record import BOXES, Recording, recordings
from reference.dmx_usb_pro.simulator import DmxUsbPro, Fixture, message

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
    while stream:
        size = data.draw(st.integers(1, len(stream)))
        pieces.receive(stream[:size])
        stream = stream[size:]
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
