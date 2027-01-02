"""A small frame is sent with the GIL, and nobody waits for a send that waits."""

import functools
import sys
import sysconfig
import threading
import time
from collections.abc import Callable, Generator
from contextlib import contextmanager

import numpy as np
import pytest
from busy_engine import SECONDS
from colors import CLOCK, captured, sent
from network_namespace import run_in_network_namespace
from test_segmentation import (
    Sender,
    Way,
    art_net,
    ddp,
    e131,
    lifx,
    osc,
    realtime,
    twinkly,
)

from led_protocols import (
    DDPSender,
    DmxUsbProEncoder,
    NanoleafSender,
    OSCSender,
    TwinklySender,
    UDPRealtimeSender,
    WizSender,
    YeelightSender,
)
from led_protocols import Sender as AnySender
from led_protocols._sender import Wire
from led_protocols.dmx_usb_pro import DmxUsbProLayout
from led_protocols.encoders import encode_openrgb
from led_protocols.frames import Frame

pytestmark = pytest.mark.skipif(
    bool(sysconfig.get_config_var("Py_GIL_DISABLED")), reason="there is no GIL"
)

LEDS = 20
SWITCH_S = 0.05
FRAMES = 1000
MEMORY = Way("capture", "127.0.0.1", 9999)


@contextmanager
def _a_busy_thread() -> Generator[None]:
    """One that computes in Python, and lets others run only every SWITCH_S."""
    interval = sys.getswitchinterval()
    done = threading.Event()

    def compute() -> None:
        while not done.is_set():
            pass

    thread = threading.Thread(target=compute)
    sys.setswitchinterval(SWITCH_S)
    try:
        thread.start()
        yield
    finally:
        done.set()
        thread.join()
        sys.setswitchinterval(interval)


def nanoleaf(leds: int, way: Way) -> NanoleafSender:
    panels = tuple(range(leds))
    return captured(
        lambda: NanoleafSender(way.host, panels, port=way.port), Wire(mode=way.mode)
    )


def _waits(send: Callable[[Frame], object]) -> float:
    """How often FRAMES frames waited for the busy thread."""
    began = time.monotonic()
    for level in range(FRAMES):
        send(np.full((LEDS, 3), level % 256, np.uint8))
    return (time.monotonic() - began) / SWITCH_S


@pytest.mark.parametrize(
    "make", [e131, art_net, ddp, realtime, osc, twinkly, lifx, nanoleaf]
)
def test_a_small_frame_does_not_wait_for_a_busy_thread(
    make: Callable[[int, Way], Sender | NanoleafSender],
) -> None:
    sender = make(LEDS, MEMORY)
    with _a_busy_thread():
        waits = _waits(sender.send)
    # The first lets the GIL go, and each after one that was slow.
    assert waits < 15


@pytest.mark.parametrize(
    "make", [e131, art_net, ddp, realtime, osc, twinkly, lifx, nanoleaf]
)
@pytest.mark.parametrize("leds", [LEDS, 4096, 4097])
def test_other_threads_run_while_a_large_frame_is_sent(
    make: Callable[[int, Way], Sender | NanoleafSender], leds: int
) -> None:
    if make is nanoleaf and leds > LEDS:
        pytest.skip("it takes fewer")
    sender = make(leds, Way("discard", "127.0.0.1", 9999))
    frames = [np.full((leds, 3), level, np.float64) for level in range(2)]
    steps = 0
    done = threading.Event()

    def count() -> None:
        nonlocal steps
        while not done.is_set():
            time.sleep(0)
            steps += 1

    thread = threading.Thread(target=count)
    interval = sys.getswitchinterval()
    try:
        thread.start()
        # From now on it only runs when send lets the GIL go by itself.
        sys.setswitchinterval(2 * SECONDS)
        time.sleep(0.01)  # It may have waited since before that.
        before = steps
        end = time.monotonic() + (SECONDS if leds > 4096 else 0.05)
        while steps == before and time.monotonic() < end:
            for frame in frames:
                sender.send(frame)
        ran = steps != before
    finally:
        sys.setswitchinterval(interval)
        done.set()
        thread.join()
    assert ran == (leds > 4096)


@pytest.mark.parametrize(
    "make",
    [
        DDPSender,
        OSCSender,
        UDPRealtimeSender,
        functools.partial(TwinklySender, token=bytes(8)),
    ],
    ids=["ddp", "osc", "realtime", "twinkly"],
)
def test_a_repeat_does_not_wait_for_a_busy_thread(
    make: Callable[[str, int], AnySender],
) -> None:
    sender = captured(lambda: make("127.0.0.1", LEDS))
    sender.send(bytes(LEDS * 3))

    def repeat(_: Frame) -> None:
        CLOCK.now += 10
        sender.service()

    with _a_busy_thread():
        waits = _waits(repeat)
    assert waits < 15
    assert len(sent(sender)) >= FRAMES


def test_a_few_pixels_do_not_wait_for_a_busy_thread() -> None:
    lamp = captured(lambda: YeelightSender("127.0.0.1", method="set_scene"))
    with pytest.raises(TimeoutError):
        lamp.connect(0)  # without waiting for the answer
    bar = captured(lambda: WizSender("127.0.0.1", run_widths=(20,) * 12))
    box = DmxUsbProEncoder()
    light = box.add(DmxUsbProLayout(pixel_count=LEDS))

    def send(frame: Frame) -> None:
        assert isinstance(frame, np.ndarray)
        lamp.send(frame[:1])
        lamp.service()
        assert not lamp.connected
        bar.send(frame[:12])
        bar.service()
        light.fill(frame)
        box.encode()

    with _a_busy_thread():
        waits = _waits(send)
    assert waits < 15


def test_encoding_a_small_frame_does_not_wait_for_a_busy_thread() -> None:
    with _a_busy_thread():
        waits = _waits(lambda frame: encode_openrgb(frame, 0))
    assert waits < 15


def test_other_threads_run_while_a_send_waits_for_the_system() -> None:
    result = run_in_network_namespace(
        """
import subprocess, threading, time
from led_protocols import DDPSender

shaped = subprocess.run(
    "tc qdisc add dev lo root tbf rate 8kbit burst 2kb limit 100mb",
    shell=True, capture_output=True, text=True,
)
if shaped.returncode:
    print(f"no tbf queue: {shaped.stderr}", file=sys.stderr)
    sys.exit(77)
light = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
light.bind(("127.0.0.1", 0))
ticks, done = 0, False

def tick():
    global ticks
    while not done:
        time.sleep(0.005)
        ticks += 1

thread = threading.Thread(target=tick, daemon=True)
thread.start()
sender = DDPSender("127.0.0.1", 480, port=light.getsockname()[1])
error = None
for frame in range(10000):
    before = ticks
    try:
        sender.send(bytes(1440))
    except OSError as caught:
        error = str(caught)
        break
during = ticks - before
done = True
thread.join()
# What is left in the queue would keep this namespace for minutes. Each packet that leaves it
# gets an ICMP answer, which waits there too, and they fill a buffer that the processor has
# for the answers of all namespaces: then it sends none, and other tests miss them.
subprocess.run("tc qdisc del dev lo root", shell=True, check=True)
print(json.dumps({"frames": frame, "error": error, "ticks": during}))
"""
    )
    # It found room for many frames first, which were sent with the GIL.
    frames, ticks = result["frames"], result["ticks"]
    assert isinstance(frames, int) and frames > 20, result
    assert result["error"] == "UDP deadline", result
    assert isinstance(ticks, int) and ticks >= 5, result
