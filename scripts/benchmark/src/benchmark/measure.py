"""Times one case as fast as it goes, with pyperf, which starts this file anew for every
few values."""

import argparse
import atexit
import functools
import json
import time
from pathlib import Path
from typing import TypedDict

import pyperf

from benchmark import network
from benchmark.adapters import open_sender
from benchmark.cases import Case, Kind
from benchmark.pictures import given
from benchmark.receivers import Sink, port_of


class Counted(TypedDict):
    """What one process sent, and what came of it. cpu is the time that its thread
    worked. packets is what the cards were given, and None without a card."""

    kind: Kind
    frames: int
    cpu: float
    packets: int | None
    failed: int
    connections: int


class Bench:
    def __init__(self, case: Case, kind: Kind, core: int, counts: Path) -> None:
        self._kind: Kind = kind
        self._frames = (
            given(case.leds, 0, case.floats),
            given(case.leds, 1, case.floats),
        )
        self._sent = 0
        self._cpu = 0.0
        self._counts = counts
        self._given = network.given()
        self._sink = Sink(port_of(case), core) if kind == "stream" else None
        card = network.CARDS.get(kind)
        host = card.receiver if card else network.LOOPBACK
        self._sender = open_sender(case, host, discard=kind == "make")
        atexit.register(self._count)

    def time(self, loops: int) -> float:
        # Never the picture that was sent last: some senders leave that out.
        frames = self._frames if self._sent % 2 == 0 else self._frames[::-1]
        self._sent += loops
        begin = time.thread_time()
        seconds = self._sender.run(lambda: self._sender.time(frames, loops))
        self._cpu += time.thread_time() - begin
        return seconds

    def _count(self) -> None:
        counted = Counted(
            kind=self._kind,
            frames=self._sent,
            cpu=self._cpu,
            packets=network.given() - self._given
            if self._kind in network.CARDS
            else None,
            failed=self._sender.failed,
            connections=self._sink.stop() if self._sink else 1,
        )
        with self._counts.open("a") as file:
            file.write(f"{json.dumps(counted)}\n")


@functools.cache
def _bench(case: Case, kind: Kind, core: int, counts: Path) -> Bench:
    return Bench(case, kind, core, counts)


OPTIONS = ("case", "core", "counts")


def main() -> None:
    network.check()

    def pass_on(command: list[str], args: argparse.Namespace) -> None:
        for option in OPTIONS:
            command.extend([f"--{option}", getattr(args, option)])

    runner = pyperf.Runner(add_cmdline_args=pass_on)
    for option in OPTIONS:
        runner.argparser.add_argument(f"--{option}", required=True)
    args = runner.parse_args()
    case = Case.parse(args.case)
    for kind in case.kinds:

        def time_case(loops: int, kind: Kind = kind) -> float:
            return _bench(case, kind, int(args.core), Path(args.counts)).time(loops)

        runner.bench_time_func(f"{case.name}/{kind}", time_case)


if __name__ == "__main__":
    main()
