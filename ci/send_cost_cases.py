"""The calls that send_cost.py counts. It starts this under callgrind, for each version.

They are the calls of a program, from Python, as that is what users get: the reading of the
array and the way into Rust are much of a small frame. The packets are made and dropped.

    send_cost_cases.py PACKAGE REPORT

PACKAGE is the folder with the led_protocols to count. REPORT gets a JSON object: how many
rounds and sends there are, and for each case why it can't run, or null.
"""

import gc
import json
import os
import sys
from collections.abc import Callable
from pathlib import Path
from typing import TYPE_CHECKING
from uuid import UUID

import numpy as np
import numpy.typing as npt

import led_protocols as led

if TYPE_CHECKING:
    from led_protocols import Sender

ROUNDS = 5
SENDS = 20  # in each round
HOST = "192.0.2.10"

Call = Callable[[], object]
Array = npt.NDArray[np.uint8] | npt.NDArray[np.float32]


class Seconds:
    """A clock that gives a second more each time.

    LIFX lights acknowledge frames, and here nobody does: a frame of the last second
    without an answer would hold the next ones back.
    """

    def __init__(self) -> None:
        self.now = 0.0

    def __call__(self) -> float:
        self.now += 1.0
        return self.now


SENDERS: dict[str, Callable[[int], "Sender"]] = {
    "sACN": lambda leds: led.E131Sender(HOST, leds, cid=UUID(int=1)),
    "Art-Net": lambda leds: led.ArtNetSender(HOST, leds),
    "DDP": lambda leds: led.DDPSender(HOST, leds),
    "UDP realtime": lambda leds: led.UDPRealtimeSender(HOST, leds),
    "OPC": lambda leds: led.OPCSender(HOST, leds),
    "OSC, three values": lambda leds: led.OSCSender(HOST, leds),
    "OSC, all values": lambda leds: led.OSCSender(
        HOST, leds, path="/leds", arguments="all"
    ),
    "LIFX": lambda leds: led.LifxSender(HOST, leds, serial=bytes(6), source=2),
    "Nanoleaf": lambda leds: led.NanoleafSender(HOST, tuple(range(leds))),
    "Twinkly": lambda leds: led.TwinklySender(HOST, leds, token=bytes(8)),
}
# float32 becomes bytes first, which is the same code for most: DDP stands for them. The
# others compare or send the floats themselves.
OF_FLOATS = ("DDP", "UDP realtime", "OSC, three values", "OSC, all values", "LIFX")


def _pictures(leds: int) -> tuple[npt.NDArray[np.uint8], npt.NDArray[np.uint8]]:
    """Two that differ, as some senders leave out a picture that stays the same."""
    both = np.random.default_rng(1).integers(0, 256, (2, leds, 3), np.uint8)
    return both[0], both[1]


def _sends(protocol: str, one: Array, other: Array) -> Call:
    # Here, so that a version without these has no comparison, and no error.
    from led_protocols._sender import Wire, _on_wire

    clock = Seconds() if protocol == "LIFX" else None
    with _on_wire(Wire(mode="discard", clock=clock)):
        sender = SENDERS[protocol](len(one))

    def frames() -> None:
        for _ in range(SENDS // 2):
            sender.send(one)
            sender.send(other)

    # A sender that leaves frames out would look fast.
    if not all(sender.send(frame) for frame in (one, other, one, other)):
        raise RuntimeError("left a frame out")
    return frames


def _uint8(protocol: str, leds: int) -> Call:
    return _sends(protocol, *_pictures(leds))


def _float32(protocol: str, leds: int) -> Call:
    one, other = _pictures(leds)
    return _sends(protocol, one.astype(np.float32), other.astype(np.float32))


def _through_python(protocol: str, leds: int) -> Call:
    """Arrays whose rows don't follow each other, which Python has to copy first."""
    one, other = _pictures(leds)
    return _sends(protocol, one[::-1], other[::-1])


def _adalight(_: str, leds: int) -> Call:
    from led_protocols.encoders import encode_adalight

    frame, _other = _pictures(leds)
    return lambda: [encode_adalight(frame, color_order="GRB") for _ in range(SENDS)]


def _openrgb(_: str, leds: int) -> Call:
    from led_protocols.encoders import encode_openrgb

    frame, _other = _pictures(leds)
    return lambda: [encode_openrgb(frame, 0) for _ in range(SENDS)]


CASES: list[tuple[str, str, Callable[[str, int], Call]]] = [
    *((protocol, "", _uint8) for protocol in SENDERS),
    *((protocol, ", float32", _float32) for protocol in OF_FLOATS),
    ("DDP", ", through Python", _through_python),
    ("Adalight", "", _adalight),
    ("OpenRGB", "", _openrgb),
]


def main(package: Path, report: Path) -> None:
    assert led.__file__ is not None
    if package.resolve() not in Path(led.__file__).resolve().parents:
        raise SystemExit(f"This is {led.__file__}, and not in {package}")
    wrong: dict[str, str | None] = {}
    gc.disable()
    for protocol, kind, prepare in CASES:
        for leds in (170, 1_000):
            name = f"{protocol}{kind}, {leds:,} LEDs"
            try:
                call = prepare(protocol, leds)
                call()
            # Whatever an older or a newer version says to these calls.
            except Exception as error:  # noqa: BLE001
                # Without the folder of this run.
                message = str(error).replace(f"{package}/", "")
                wrong[name] = f"{type(error).__name__}: {message}"
                continue
            wrong[name] = None
            gc.collect()
            # Nobody else calls this. Callgrind writes down its counts each time.
            os.getpgrp()
            for _ in range(ROUNDS):
                call()
                os.getpgrp()
    report.write_text(json.dumps({"rounds": ROUNDS, "sends": SENDS, "cases": wrong}))


if __name__ == "__main__":
    main(Path(sys.argv[1]), Path(sys.argv[2]))
