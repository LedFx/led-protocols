"""WizSender: its settings, its key, its pace and UDP ownership."""

import json
import socket
import threading
import time
from collections.abc import Iterator
from contextlib import closing

import numpy as np
import pytest
from busy_engine import assert_waits_without_the_gil
from colors import captured, sent
from numpy.typing import NDArray
from reference.wiz.simulator import INVALID_PARAMS, SECURITY_ERROR, WizLamp

from led_protocols import WizSender
from led_protocols._sender import Wire

#: The key of pywizlight's own tests: 00 11 22 and so on to ff.
KEY = bytes(range(0, 256, 17))


def test_an_invalid_frame_sends_nothing() -> None:
    sender = captured(lambda: WizSender("127.0.0.1", run_widths=(1, 1)))
    for frame in (
        np.array([[1, 2, 3], [4, 5, np.nan]]),
        np.array([[1, 2, 3], [4, np.nan, 6]], np.float32),
        np.zeros((1, 3)),
        np.zeros((3, 3)),
        np.zeros((2, 4)),
        bytes(5),
    ):
        with pytest.raises(ValueError):
            sender.send(frame)
    assert sent(sender) == []
    # Nor does it count as the picture that the lamp shows.
    assert sender.send(bytes(6))


@pytest.mark.parametrize(
    ("changes", "error"),
    [
        ({"port": 0}, ValueError),
        ({"run_widths": ()}, ValueError),
        ({"run_widths": (1,) * 13}, ValueError),
        ({"run_widths": (1, 0)}, ValueError),
        ({"run_widths": (256,)}, ValueError),
        ({"run_widths": [1]}, TypeError),
        ({"run_widths": (1.0,)}, TypeError),
        ({"scene_id": 255}, ValueError),
        ({"min_dimming": 0}, ValueError),
        ({"min_dimming": 101}, ValueError),
        ({"off_for_black": 1}, TypeError),
        ({"key": bytes(15)}, ValueError),
        ({"key": KEY.hex()}, TypeError),
        ({"frames_per_second": 0}, ValueError),
        ({"frames_per_second": 31}, ValueError),
    ],
)
def test_settings_a_lamp_cannot_have_are_refused(
    changes: dict[str, object], error: type[Exception]
) -> None:
    with pytest.raises(error):
        captured(lambda: WizSender("127.0.0.1", **changes))  # type: ignore[arg-type]


def test_a_sender_without_settings_is_for_one_color() -> None:
    sender = captured(lambda: WizSender("192.0.2.10"))
    assert repr(sender) == "WizSender('192.0.2.10', 1 LED)"
    assert sender.pixel_count == 1
    with pytest.raises(ValueError, match="^1 LED needs 3 values, not 6$"):
        sender.send(bytes(6))
    assert sender.send(bytes([255, 0, 0]))
    assert sender._engine.captures()[0][1] == "192.0.2.10:38899"


def test_a_signature_of_service_and_of_the_dark_picture_is_a_new_one() -> None:
    """A lamp refuses one that is about a minute old."""
    now = 0.0
    wire = Wire(mode="capture", clock=lambda: now)
    sender = captured(lambda: WizSender("127.0.0.1", key=KEY), wire)
    sender.send(bytes([255, 0, 0]))
    signed_at = time.time()
    while time.time() < int(signed_at) + 1:
        time.sleep(0.05)
    now = 1.0
    sender.service()
    sender.close(blackout=True)
    first, *others = [json.loads(packet)["params"]["sigTs"] for packet in sent(sender)]
    assert all(other > first for other in others)
    lamp = WizLamp(key=KEY)
    for packet, leds in zip(
        sent(sender), ([(255, 0, 0)], [(255, 0, 0)], [(0, 0, 0)]), strict=True
    ):
        lamp.receive(packet)
        assert lamp.leds == leds
    assert lamp.refused == []


@pytest.mark.parametrize("off_for_black", [False, True])
@pytest.mark.parametrize("runs", [None, (1, 1)])
def test_a_blackout_switches_the_lamp_off_and_the_next_frame_switches_it_on(
    off_for_black: bool, runs: tuple[int, ...] | None
) -> None:
    def sender() -> WizSender:
        return captured(
            lambda: WizSender("127.0.0.1", run_widths=runs, off_for_black=off_for_black)
        )

    lamp = WizLamp(segments=len(runs) if runs else None)
    frame = bytes([255, 0, 0]) * len(lamp.leds)
    for _ in range(2):
        light = sender()
        assert light.send(frame)
        # The dark picture doesn't wait for the pace.
        assert not light.send(frame[::-1])
        light.close(blackout=True)
        shown, off = sent(light)
        lamp.receive(shown)
        assert lamp.leds == [(255, 0, 0)] * len(lamp.leds)
        lamp.receive(off)
        assert lamp.leds == [(0, 0, 0)] * len(lamp.leds)
        assert json.loads(off)["params"] == {"state": False}
    assert lamp.refused == []


def test_service_shows_the_dropped_frame_when_the_pace_allows_it() -> None:
    now = 0.0
    wire = Wire(mode="capture", clock=lambda: now)
    sender = captured(lambda: WizSender("127.0.0.1", frames_per_second=10), wire)
    lamp = WizLamp()
    shown = []
    assert sender.send(bytes([255, 0, 0]))
    now = 0.05
    assert not sender.send(bytes([0, 255, 0]))
    assert not sender.send(bytes([0, 0, 255]))
    for tick in range(5, 130):
        now = tick / 100
        before = len(sent(sender))
        sender.service()
        for packet in sent(sender)[before:]:
            lamp.receive(packet)
            shown.append((now, lamp.leds))
    assert shown == [(0.1, [(0, 0, 255)]), (1.1, [(0, 0, 255)])]


def test_the_key_stands_in_no_repr_no_error_and_no_attribute() -> None:
    secret = b"SeCrEt-HoMe-KeY!"
    sender = captured(lambda: WizSender("127.0.0.1", key=secret))
    with pytest.raises(ValueError) as refused:
        WizSender("127.0.0.1", key=secret + b"?")
    with pytest.raises((TypeError, ValueError)) as refused_natively:
        type(sender._engine)(
            "127.0.0.1:38899", None, 258, 10, False, secret + b"?", 20, "capture"
        )
    sender.send(bytes([1, 2, 3]))
    for text in (
        repr(sender),
        repr(vars(sender)),
        repr(sender._engine),
        str(refused.value),
        str(refused_natively.value),
        sent(sender)[0].decode(),
    ):
        assert "SeCrEt" not in text
        assert secret.hex() not in text
        assert str(list(secret))[1:-1] not in text


@pytest.fixture
def lamp_at() -> Iterator[tuple[WizLamp, int]]:
    """A lamp that only takes signed requests, and its port."""
    lamp = WizLamp(key=KEY)
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as receiver:
        receiver.bind(("127.0.0.1", 0))
        port = int(receiver.getsockname()[1])

        def run() -> None:
            while True:
                data, address = receiver.recvfrom(2048)
                if not data:
                    return
                lamp.receive(data)
                receiver.sendto(lamp.answers[-1], address)

        thread = threading.Thread(target=run)
        thread.start()
        try:
            yield lamp, port
        finally:
            with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as stop:
                stop.sendto(b"", ("127.0.0.1", port))
            thread.join(10)


def stream(sender: WizSender, seconds: float) -> int:
    """Send a new color every few milliseconds. Returns how many went out."""
    frame: NDArray[np.uint8] = np.array([[9, 200, 0]], np.uint8)
    count, until = 0, time.monotonic() + seconds
    while time.monotonic() < until:
        frame[0, 0] = frame[0, 0] % 250 + 1
        count += sender.send(frame)
        time.sleep(0.003)
    return count


def test_a_stream_over_the_network_keeps_its_pace(lamp_at: tuple[WizLamp, int]) -> None:
    lamp, port = lamp_at
    sender = WizSender("127.0.0.1", port=port, key=KEY)
    assert 1 <= stream(sender, 1) <= 21
    assert lamp.refused == []
    assert sender.refusal is None
    sender.close()
    sender.close()
    assert sender.closed
    with pytest.raises(RuntimeError):
        sender.send(bytes(3))


@pytest.mark.parametrize(
    ("key", "refusal"), [(None, INVALID_PARAMS), (bytes(16), SECURITY_ERROR)]
)
def test_the_sender_says_that_the_lamp_refuses(
    lamp_at: tuple[WizLamp, int], key: bytes | None, refusal: int
) -> None:
    lamp, port = lamp_at
    with closing(WizSender("127.0.0.1", port=port, key=key)) as sender:
        give_up_at = time.monotonic() + 10
        while sender.refusal is None and time.monotonic() < give_up_at:
            stream(sender, 0.05)
        assert sender.refusal == refusal
        assert lamp.leds == [(0, 0, 0)]


def test_the_refusal_waits_without_the_gil() -> None:
    sender = captured(lambda: WizSender("127.0.0.1"))
    assert_waits_without_the_gil(sender._engine._test_hold_lock, lambda: sender.refusal)
    sender.close()
