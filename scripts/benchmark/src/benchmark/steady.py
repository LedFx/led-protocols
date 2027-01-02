"""One case at 60 frames a second: when its packets arrive, and what a light shows."""

import json
import statistics
import subprocess
import sys
import tempfile
from collections.abc import Sequence
from itertools import pairwise
from pathlib import Path
from typing import TypedDict

from benchmark.cases import PROTOCOLS, Case
from benchmark.pace import MOVING, frames
from benchmark.receivers import Packet, read
from benchmark.shown import play


class Spread(TypedDict):
    """Milliseconds."""

    median: float
    p99: float
    most: float


class Steady(TypedDict):
    """between: the time from a frame's first packet to that of the next frame.
    within: from a frame's first packet to its last one.

    complete: how many frames arrived with all their packets.

    These are None over a bad network, where nothing tells which frame a packet is of.
    The light's part is None for a frame that is larger than the light.
    """

    case: str
    network: str
    version: str
    load: float
    failed: int
    sent: int
    arrived: int
    dropped: int | None
    between: Spread | None
    within: Spread | None
    complete: int | None
    frames: int
    whole: int | None
    torn: float | None
    wrong: int | None
    settled: float | None


def run(
    case: Case,
    bad: str,
    packets_per_frame: int,
    cores: tuple[int, int],
    environment: dict[str, str],
    version: str,
) -> Steady:
    with tempfile.TemporaryDirectory() as folder:
        recording, result = Path(folder) / "recording.pcapng", Path(folder) / "result"
        subprocess.run(
            [
                *("taskset", "--cpu-list", str(cores[0])),
                *(sys.executable, "-m", "benchmark.pace", case.name, str(cores[1])),
                *(str(recording), str(result)),
            ],
            check=True,
            env=environment,
        )
        packets = read(recording)
        answer = json.loads(result.read_text())
    sent: list[int] = answer["sent"]
    # Some send nothing while the picture stands still, so this counts the others.
    moving = [packet for packet in packets if packet.nanoseconds < sent[MOVING]]
    steady = Steady(
        case=case.name,
        network=bad,
        version=version,
        failed=answer["failed"],
        load=float(Path("/proc/loadavg").read_text().split()[0]),
        sent=MOVING * packets_per_frame,
        arrived=len(moving),
        dropped=answer["kernel_drops"],
        between=None,
        within=None,
        complete=None,
        frames=MOVING,
        whole=None,
        torn=None,
        wrong=None,
        settled=None,
    )
    if bad == "none":
        arrivals = _by_frame(moving, sent)
        steady["between"] = _spread(
            [after[0] - before[0] for before, after in pairwise(arrivals)]
        )
        steady["complete"] = sum(len(times) == packets_per_frame for times in arrivals)
        steady["within"] = _spread([times[-1] - times[0] for times in arrivals])
    if case.leds == PROTOCOLS[case.protocol].light:
        shown = play(case.protocol, packets, frames(case), sent[:-1])
        steady["whole"] = shown.whole
        steady["torn"] = shown.torn
        steady["wrong"] = shown.wrong
        steady["settled"] = shown.settled
    return steady


def _by_frame(packets: Sequence[Packet], sent: Sequence[int]) -> list[list[int]]:
    """Times of arrival for each frame. On this computer's own loopback a packet is
    there before the sender's call is back, so the calls divide them."""
    arrivals: list[list[int]] = [[] for _ in range(MOVING)]
    frame = 0
    for packet in packets:
        while packet.nanoseconds >= sent[frame + 1]:
            frame += 1
        arrivals[frame].append(packet.nanoseconds)
    return [times for times in arrivals if times]


def _spread(nanoseconds: list[int]) -> Spread:
    values = sorted(value / 1e6 for value in nanoseconds)
    return Spread(
        median=statistics.median(values),
        p99=values[round(0.99 * (len(values) - 1))],
        most=values[-1],
    )
