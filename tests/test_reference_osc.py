"""What an OSC server gets, read after the specification."""

import struct
from typing import get_args

import pytest
from colors import CLOCK, DTYPES, captured, frame_of, send_at, sent, shown
from reference.osc.simulator import OscServer

from led_protocols import OSCSender
from led_protocols.osc import OSCArguments

MODES: tuple[OSCArguments, ...] = get_args(OSCArguments)


def osc(pixels: int, mode: OSCArguments, path: str = "/led/{address}") -> OSCSender:
    return captured(
        lambda: OSCSender("127.0.0.1", pixels, path, arguments=mode, first_address=5)
    )


@pytest.mark.parametrize("dtype", DTYPES)
@pytest.mark.parametrize("mode", MODES)
@pytest.mark.parametrize("pixels", [1, 2, 9, 200])
def test_every_led_gets_its_level(pixels: int, mode: OSCArguments, dtype: str) -> None:
    addresses = {"three_addresses": pixels * 3, "all": 1}.get(mode, pixels)
    names = [f"/led/{5 + i}" for i in range(addresses)]
    server, sender = OscServer(names), osc(pixels, mode)
    for number in range(3):
        before = len(sent(sender))
        frame = frame_of(pixels, dtype, number)
        send_at(sender, frame, number)
        for packet in sent(sender)[before:]:
            server.receive(packet)
        assert server.leds == [led[:3] for led in shown(frame)]
    assert not server.refused
    assert server.invoked == names * 3


@pytest.mark.parametrize("mode", MODES)
def test_service_mends_a_still_picture_whose_messages_got_lost(
    mode: OSCArguments,
) -> None:
    addresses = {"three_addresses": 27, "all": 1}.get(mode, 9)
    names = [f"/led/{number}" for number in range(addresses)]
    server = OscServer(names)
    sender = captured(lambda: OSCSender("127.0.0.1", 9, arguments=mode))
    frame = frame_of(9, "uint8")
    send_at(sender, frame, 0)
    lost = len(sent(sender))
    for CLOCK.now in (0.5, 0.999, 1.0, 1.5):
        sender.service()
        sender.send(frame)
    for packet in sent(sender)[lost:]:
        server.receive(packet)
    assert server.invoked == names
    assert server.leds == [led[:3] for led in shown(frame)]


def test_the_usual_messages_need_no_arrays() -> None:
    sender = captured(lambda: OSCSender("127.0.0.1", 2))
    sender.send(bytes([0, 255, 0, 255, 0, 255]))
    assert all(b",fff\0" in packet for packet in sent(sender))
    server = OscServer(["/led/0", "/led/1"])
    for packet in sent(sender):
        server.receive(packet)
    assert server.methods == {"/led/0": [0.0, 1.0, 0.0], "/led/1": [1.0, 0.0, 1.0]}


@pytest.mark.parametrize("length", range(1, 10))
def test_an_address_of_any_length(length: int) -> None:
    """Its zeros fill it to four bytes, at least one of them."""
    path = "/" + "x" * length
    server = OscServer([path])
    sender = osc(1, "three", path)
    sender.send(bytes([0, 51, 255]))
    server.receive(sent(sender)[0])
    assert server.methods[path] == [
        0.0,
        struct.unpack("f", struct.pack("f", 0.2))[0],
        1.0,
    ]


@pytest.mark.parametrize("letter", ["x", "ü", "灯", "💡"])
@pytest.mark.parametrize("length", range(1, 10))
def test_an_address_with_any_letters(letter: str, length: int) -> None:
    """Its zeros fill it to four bytes, and not to four letters."""
    path = "/" + letter * length + "/{address}"
    server = OscServer([path.format(address=5 + i) for i in range(2)], "utf-8")
    sender = osc(2, "three", path)
    sender.send(bytes([0, 51, 255, 1, 2, 3]))
    for packet in sent(sender):
        server.receive(packet)
    assert not server.refused
    assert server.leds == [(0, 51, 255), (1, 2, 3)]


def test_a_server_that_keeps_to_ascii_drops_other_letters() -> None:
    server, sender = OscServer(["/küche/5"]), osc(1, "three", "/küche/{address}")
    sender.send(bytes(3))
    server.receive(sent(sender)[0])
    assert server.refused == ["a string that isn't ascii"]


def test_an_address_with_an_umlaut_has_these_bytes() -> None:
    """Those that python-osc 1.10.3 makes of it."""
    sender = osc(1, "three", "/küche/{address}")
    sender.send(bytes([255, 0, 0]))
    assert sent(sender) == [b"/k\xc3\xbcche/5\0\0\0,fff\0\0\0\0\x3f\x80\0\0" + bytes(8)]


def test_the_simulator_reads_the_examples_of_the_specification() -> None:
    server = OscServer(["/oscillator/4/frequency", "/foo"])
    server.receive(
        bytes.fromhex(
            "2f6f7363 696c6c61 746f722f 342f6672 65717565 6e637900 2c660000 43dc0000"
        )
    )
    assert server.methods["/oscillator/4/frequency"] == [440.0]
    server.receive(
        bytes.fromhex(
            "2f666f6f 00000000 2c696973 66660000 000003e8 ffffffff 68656c6c 6f000000"
            "3f9df3b6 40b5b22d"
        )
    )
    *exact, first, second = server.methods["/foo"]
    assert exact == [1000, -1, "hello"]
    assert (first, second) == (pytest.approx(1.234), pytest.approx(5.678))
    assert not server.refused


def message(address: str) -> bytes:
    text = address.encode() + b"\0"
    return text + bytes(-len(text) % 4) + b",\0\0\0"


def test_a_bundle_invokes_the_methods_in_its_order() -> None:
    """The example of the specification, where any order within a pattern is right."""
    third = ["/third/a", "/third/b", "/third/c"]
    server = OscServer([*third, "/second/1", "/second/2", "/first/this/one"])
    bundle = b"#bundle\0" + bytes(7) + b"\1"
    for address in ("/first/this/one", "/second/[1-2]", "/third/*"):
        part = message(address)
        bundle += len(part).to_bytes(4, "big") + part
    server.receive(bundle)
    assert server.invoked == ["/first/this/one", "/second/1", "/second/2", *third]


@pytest.mark.parametrize(
    "pattern,matches",
    [
        ("/a/?", ["/a/b", "/a/c", "/a/-"]),
        ("/a/[!b]", ["/a/c", "/a/-"]),
        ("/a/[b-]", ["/a/b", "/a/-"]),
        ("/{a,bc}/b", ["/a/b", "/bc/b"]),
        ("/*/b", ["/a/b", "/bc/b"]),
        ("/a", []),
    ],
)
def test_the_simulator_matches_patterns(pattern: str, matches: list[str]) -> None:
    server = OscServer(["/a/b", "/a/c", "/a/-", "/bc/b"])
    server.receive(message(pattern))
    assert server.invoked == matches


def test_the_simulator_refuses_broken_packets() -> None:
    server, sender = OscServer(["/led/5"]), osc(1, "one")
    sender.send(bytes([1, 2, 3]))
    packet = sent(sender)[0]
    for broken in (
        b"",
        packet[:-1],
        packet[:-4],
        packet + bytes(4),
        b"x" + packet[1:],
        packet.replace(b",", b"f"),
        packet.replace(b"]", b"f"),
        packet.replace(b"f]", b"z]"),
        packet.replace(b"]\0", b"\0\0"),
        packet.replace(b"]\0", b"]\1"),
        packet.replace(b"/led/5", b"/led/6"),
        packet.replace(b"/led/5", b"/led/\xff"),
    ):
        server.receive(broken)
    assert len(server.refused) == 12 and not server.invoked
