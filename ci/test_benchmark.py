"""What scripts/benchmark says of a run, checked with packets made here."""

import dataclasses
import struct
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts/benchmark/src"))

from benchmark import faults
from benchmark.cases import ALL_PLAIN, PROTOCOLS, Case, all_cases
from benchmark.pictures import Frame, given, picture
from benchmark.plain import PLAIN_SENDERS
from benchmark.receivers import Packet, read
from benchmark.sender import Nowhere
from benchmark.shown import play, shows

LEDS = 1_000
STEP = 1_000_000_000 // 60


def _ddp(frame: Frame) -> list[bytes]:
    data = frame.tobytes()
    return [
        struct.pack(
            ">BBBBIH", 0x41 if at + 1440 >= len(data) else 0x40, 0, 11, 1, at, len(part)
        )
        + part
        for at in range(0, len(data), 1440)
        if (part := data[at : at + 1440])
    ]


def _run(moving: int, still: int) -> tuple[list[Frame], list[int], list[Packet]]:
    """Frames as benchmark/pace.py sends them: each picture new, then the last again."""
    frames = [
        picture(LEDS, min(number, moving - 1)) for number in range(moving + still)
    ]
    sent = [number * STEP for number in range(len(frames))]
    packets = [
        Packet(at + 1000 * (index + 1), packet)
        for at, frame in zip(sent, frames, strict=True)
        for index, packet in enumerate(_ddp(frame))
    ]
    return frames, sent, packets


def test_a_good_run_shows_every_frame_at_once() -> None:
    frames, sent, packets = _run(10, 5)
    shown = play("ddp", packets, frames, sent)
    assert (shown.whole, shown.torn, shown.wrong) == (10, 0, 0)
    assert shown.settled is not None and shown.settled < 2


def test_a_lost_packet_mixes_two_frames_until_the_next_one() -> None:
    frames, sent, packets = _run(10, 5)
    del packets[4 * 3 + 1]
    shown = play("ddp", packets, frames, sent)
    assert (shown.whole, shown.wrong) == (9, 0)
    time = sent[-1] + 50_000_000
    assert abs(shown.torn * time - STEP) < 2_000_000


def test_what_is_lost_at_the_end_stays_wrong() -> None:
    frames, sent, packets = _run(10, 0)
    del packets[-2]
    shown = play("ddp", packets, frames, sent)
    assert (shown.whole, shown.wrong, shown.settled) == (9, 480, None)


def test_a_repeated_picture_mends_a_lost_packet() -> None:
    frames, sent, packets = _run(10, 5)
    del packets[9 * 3 + 1]
    shown = play("ddp", packets, frames, sent)
    assert (shown.whole, shown.wrong) == (10, 0)
    assert shown.settled is not None
    assert abs(shown.settled * 1_000_000 - STEP) < 2_000_000


def test_a_wrong_packet_is_noticed_before_measuring() -> None:
    packets = _ddp(picture(LEDS, 0))
    assert shows("ddp", packets, picture(LEDS, 0))
    assert not shows("ddp", packets, picture(LEDS, 1))
    assert not shows("ddp", packets[:-1], picture(LEDS, 0))


@pytest.mark.parametrize("name", ALL_PLAIN)
@pytest.mark.parametrize("protocol", PROTOCOLS)
def test_a_light_understands_plain_python(
    protocol: str, name: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    case = Case(protocol, PROTOCOLS[protocol].light, name)
    sender = PLAIN_SENDERS[protocol](case, "127.0.0.1", discard=True)
    packets: list[bytes] = []

    def keep(_: Nowhere, data: bytes | bytearray) -> int:
        packets.append(bytes(data))
        return len(data)

    monkeypatch.setattr(Nowhere, "send", keep)
    for number in (0, 1):
        packets.clear()
        sender.send(given(case.leds, number, case.floats))
        assert shows(protocol, packets, picture(case.leds, number))


def test_a_recording_gives_back_its_packets(tmp_path: Path) -> None:
    def block(kind: int, body: bytes) -> bytes:
        body += bytes(-len(body) % 4)
        size = struct.pack("<I", 12 + len(body))
        return struct.pack("<I", kind) + size + body + size

    at = 1_800_000_000_123_456_789
    file = tmp_path / "recording.pcapng"
    file.write_bytes(
        block(0x0A0D0D0A, bytes(16))
        + block(1, bytes(8))
        + b"".join(
            block(
                6,
                struct.pack(
                    "<IIIII", 0, at >> 32, at & 0xFFFFFFFF, *[28 + len(content)] * 2
                )
                + bytes(28)
                + content,
            )
            for content in (b"first", b"")
        )
        + block(5, bytes(12))
    )
    assert read(file) == [Packet(at, b"first"), Packet(at, b"")]


def test_a_case_is_found_again_by_its_name() -> None:
    for case in all_cases():
        assert Case.parse(case.name) == case


def test_what_is_wrong_with_a_case_has_a_name() -> None:
    good = faults.Speed(
        rounds={"offload": [1.00, 1.04], "make": [1.0, 2.0]},
        expected=600,
        given=600,
        failed=0,
        reconnected=0,
    )
    assert faults.of_speed(good) == []
    assert faults.of_speed(good, spread=0.03) == ["its rounds differ by 4% (offload)"]
    bad = dataclasses.replace(good, given=599, failed=2, reconnected=1)
    assert faults.of_speed(bad) == [
        "it could not send 2 frames",
        "it connected again 1 times",
        "it sent 599 packets and not 600",
    ]
    tcp = dataclasses.replace(good, expected=None, given=None)
    assert faults.of_speed(tcp) == []
    assert faults.of_calls(220, 220, 0, 0) == []
    assert faults.of_calls(None, None, 1, 1) == [
        "it could not send 1 frames in single calls",
        "it connected again 1 times in single calls",
    ]
    assert not faults.calls_differ([[10.0, 10.0, 90.0], [10.9, 10.9, 10.9]])
    assert faults.calls_differ([[10.0, 10.0, 90.0], [11.1, 11.1, 11.1]])
    assert faults.of_steady(300, 300, 0) == []
    assert faults.of_steady(300, 299, 1) == [
        "it could not send 1 frames at a steady speed",
        "299 packets arrived at a steady speed and not 300",
    ]
