"""How long one call takes at 60 frames a second, as a program makes it that sleeps and
computes in between. Only the call is timed: not the sleep, and not the frame."""

import json
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from typing import TypedDict

import numpy as np

from benchmark import network
from benchmark.adapters import open_sender
from benchmark.cases import FRAMES_PER_SECOND, STREAMS, Case
from benchmark.pictures import given
from benchmark.receivers import Sink, port_of

FIRST = 20  # These are sent, but not counted.
CALLS = 200
# With more LEDs some senders need longer than the time between two frames.
LARGEST = 10_000


class Calls(TypedDict):
    """expected and given: packets, or None for TCP. seconds has every counted call."""

    case: str
    version: str
    load: float
    failed: int
    reconnected: int
    expected: int | None
    given: int | None
    seconds: list[float]


def run(
    case: Case,
    packets_per_frame: int | None,
    cores: tuple[int, int],
    environment: dict[str, str],
    version: str,
) -> Calls:
    with tempfile.TemporaryDirectory() as folder:
        result = Path(folder) / "result"
        subprocess.run(
            [
                *("taskset", "--cpu-list", str(cores[0])),
                *(sys.executable, "-m", "benchmark.calls", case.name, str(cores[1])),
                str(result),
            ],
            check=True,
            env=environment,
        )
        answer = json.loads(result.read_text())
    return Calls(
        case=case.name,
        version=version,
        load=float(Path("/proc/loadavg").read_text().split()[0]),
        expected=None
        if packets_per_frame is None
        else (FIRST + CALLS) * packets_per_frame,
        **answer,
    )


def main() -> None:
    network.check()
    name, core, result = sys.argv[1:]
    case = Case.parse(name)
    stream = case.sender in STREAMS
    sink = Sink(port_of(case), int(core)) if stream else None
    host = network.LOOPBACK if stream else network.CARDS["offload"].receiver
    before = network.given()
    sender = open_sender(case, host)
    pictures = [
        given(case.leds, number, case.floats) for number in range(FIRST + CALLS)
    ]
    frame = np.empty_like(pictures[0])
    seconds: list[float] = []

    def pace() -> None:
        begin = time.monotonic()
        for number, picture in enumerate(pictures, start=1):
            left = begin + number / FRAMES_PER_SECOND - time.monotonic()
            if left > 0:
                time.sleep(left)
            # A program has just computed its frame, so that it is in the cache.
            np.copyto(frame, picture)
            seconds.append(sender.time((frame, frame), 1))

    sender.run(pace)
    Path(result).write_text(
        json.dumps(
            {
                "failed": sender.failed,
                "reconnected": max(0, sink.stop() - 1) if sink else 0,
                "given": None if stream else network.given() - before,
                "seconds": seconds[FIRST:],
            }
        )
    )
    sender.close()


if __name__ == "__main__":
    main()
