"""WizSender: its settings, its key, its pace and UDP ownership."""

import socket
import threading
import time
from collections.abc import Iterator
from contextlib import closing

import numpy as np
import pytest
from busy_engine import assert_waits_without_the_gil
from colors import sent
from numpy.typing import NDArray
from reference.wiz.simulator import INVALID_PARAMS, SECURITY_ERROR, WizLamp

from led_protocols import WizSender

#: The key of pywizlight's own tests: 00 11 22 and so on to ff.
KEY = bytes(range(0, 256, 17))


def test_an_invalid_frame_sends_nothing() -> None:
    sender = WizSender._test_sender(run_widths=(1, 1))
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
        WizSender._test_sender(**changes)  # type: ignore[arg-type]


def test_the_key_stands_in_no_repr_no_error_and_no_attribute() -> None:
    secret = b"SeCrEt-HoMe-KeY!"
    sender = WizSender._test_sender(key=secret)
    with pytest.raises(ValueError) as refused:
        WizSender._test_sender(key=secret + b"?")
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
    sender = WizSender(destination="127.0.0.1", port=port, key=KEY)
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
    with closing(WizSender(destination="127.0.0.1", port=port, key=key)) as sender:
        give_up_at = time.monotonic() + 10
        while sender.refusal is None and time.monotonic() < give_up_at:
            stream(sender, 0.05)
        assert sender.refusal == refusal
        assert lamp.leds == [(0, 0, 0)]


@pytest.mark.parametrize("operation", ["send", "close", "refusal"])
def test_contended_calls_release_the_gil(operation: str) -> None:
    sender = WizSender._test_sender()
    calls = {
        "send": lambda: sender.send(bytes(3)),
        "close": sender.close,
        "refusal": lambda: sender.refusal,
    }
    try:
        assert_waits_without_the_gil(sender._engine._test_hold_lock, calls[operation])
    finally:
        sender.close()
