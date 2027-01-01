"""What a light shows of the packets that reached it.

The lights are those of tests/reference, made from the lights' own sources. They know
nothing of any sender. This file only gives them the packets at the right time.
"""

import sys
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Protocol

import numpy as np

from benchmark.cases import LEDS_PER_UNIVERSE
from benchmark.native import REPOSITORY
from benchmark.pictures import Frame
from benchmark.receivers import Packet

sys.path.insert(0, str(REPOSITORY / "tests"))

from reference.light import Light
from reference.opc.simulator import OpcStrand
from reference.osc.simulator import OscServer
from reference.wled.simulator import (
    ART_NET_PORT,
    DDP_PORT,
    REALTIME_PORT,
    SACN_PORT,
    UNIVERSES,
    Wled,
)

MILLISECOND = 1_000_000
WLED_PORTS = {
    "sacn": SACN_PORT,
    "artnet": ART_NET_PORT,
    "ddp": DDP_PORT,
    "realtime": REALTIME_PORT,
}


class Clock(Protocol):
    def wait(self, seconds: float) -> None: ...


class Wall:
    """Enough lights for all LEDs, next to each other. Each hears every packet."""

    def __init__(self, protocol: str, leds: int) -> None:
        self._leds = leds
        self._clocks: list[Clock] = []
        self._lights: list[Light] = []
        if protocol == "opc":
            self._lights.append(OpcStrand(leds))
        elif protocol == "osc":
            self._lights.append(OscServer([f"/led/{led}" for led in range(leds)]))
        elif protocol == "osc-all":
            self._lights.append(OscServer(["/leds"]))
        else:
            port = WLED_PORTS[protocol]
            universes = protocol in ("sacn", "artnet")
            size = UNIVERSES * LEDS_PER_UNIVERSE if universes else leds
            for index, first in enumerate(range(0, leds, size)):
                universe = index * UNIVERSES + (protocol == "sacn")
                wled = Wled(
                    min(size, leds - first), port=port, universe=universe, busy=True
                )
                self._lights.append(wled)
                self._clocks.append(wled)

    def receive(self, content: bytes) -> None:
        for light in self._lights:
            light.receive(content)

    def wait(self, milliseconds: int) -> None:
        for clock in self._clocks:
            clock.wait(milliseconds / 1000)

    @property
    def levels(self) -> Frame:
        colors = [color[:3] for light in self._lights for color in light.leds]
        levels = np.zeros((self._leds, 3), np.uint8)
        if colors:
            levels[: len(colors)] = colors
        return levels


def shows(protocol: str, packets: Sequence[bytes], frame: Frame) -> bool:
    """Whether the lights show this frame after these packets."""
    wall = Wall(protocol, len(frame))
    for packet in packets:
        wall.receive(packet)
    wall.wait(20)
    return np.array_equal(wall.levels, frame)


@dataclass(frozen=True)
class Shown:
    """What a light made of a run.

    whole: how many frames it showed at some time with every LED right.
    torn: the part of the time in which its LEDs were of different frames.
    wrong: how many LEDs are wrong at the end, when the picture has long stood still.
    settled: milliseconds from sending the last new picture until it stayed right.
    """

    whole: int
    torn: float
    wrong: int
    settled: float | None


def play(
    protocol: str,
    packets: Sequence[Packet],
    frames: Sequence[Frame],
    sent: Sequence[int],
) -> Shown:
    """Play a recording to a light, millisecond by millisecond.

    frames has the picture of each call of the sender, and sent when it was called.
    The last ones are all the same.
    """
    wall = Wall(protocol, len(frames[0]))
    numbers = {frame.tobytes(): number for number, frame in enumerate(frames)}
    last = frames[-1].tobytes()
    first_last = next(n for n, frame in enumerate(frames) if frame.tobytes() == last)
    numbers[last] = first_last
    start = sent[0]
    end = max(sent[-1], packets[-1].nanoseconds if packets else 0) + 50 * MILLISECOND

    whole: set[int] = set()
    torn = 0
    started = False
    right_since: int | None = None
    levels = b""
    waiting = list(reversed(packets))
    for now in range(start, end, MILLISECOND):
        # Within a millisecond only whole pictures between packets are looked for.
        while waiting and waiting[-1].nanoseconds < now + MILLISECOND:
            wall.receive(waiting.pop().content)
            if (
                protocol in INSTANT
                and (at := numbers.get(wall.levels.tobytes())) is not None
            ):
                whole.add(at)
                started = True
        wall.wait(1)
        levels = wall.levels.tobytes()
        number = numbers.get(levels)
        if number is not None:
            whole.add(number)
            started = True
        elif started:
            torn += 1
        if levels != last:
            right_since = None
        elif right_since is None:
            right_since = now
    wrong = np.any(np.frombuffer(levels, np.uint8).reshape(-1, 3) != frames[-1], axis=1)
    return Shown(
        whole=len(whole),
        torn=torn * MILLISECOND / (end - start),
        wrong=int(wrong.sum()),
        settled=None
        if right_since is None
        else max(0, right_since - sent[first_last]) / MILLISECOND,
    )


# These show each packet at once, and not when their loop comes to it.
INSTANT = {"realtime", "opc", "osc-all"}
