"""Sends the frames of one case at a steady 60 a second, and records what arrives."""

import json
import sys
import time
from pathlib import Path

from benchmark import network
from benchmark.adapters import open_sender
from benchmark.cases import FRAMES_PER_SECOND, PROTOCOLS, Case
from benchmark.pictures import Frame, picture
from benchmark.receivers import Recorder, port_of

MOVING = 300
INTERVAL = 1_000_000_000 // FRAMES_PER_SECOND
# Sleeping ends late, by more on some systems than on others. So the last part of a
# wait is spent looking at the clock.
AWAKE = 1_000_000


def frames(case: Case) -> list[Frame]:
    """The pictures of a run: each a new one at first, then the last one again."""
    moving = [picture(case.leds, number) for number in range(MOVING)]
    return moving + [moving[-1]] * PROTOCOLS[case.protocol].still


def main() -> None:
    network.check()
    name, core, recording, result = sys.argv[1:]
    case = Case.parse(name)
    pictures = frames(case)
    sent: list[int] = []
    sender = open_sender(case, network.LOOPBACK)

    def pace() -> None:
        begin = time.monotonic_ns() + 100_000_000
        for number, frame in enumerate(pictures):
            due = begin + number * INTERVAL
            if (left := due - AWAKE - time.monotonic_ns()) > 0:
                time.sleep(left / 1e9)
            while time.monotonic_ns() < due:
                pass
            sent.append(time.time_ns())
            sender.send(frame)
        sent.append(time.time_ns())

    with Recorder(port_of(case), int(core), Path(recording)) as recorder:
        sender.run(pace)
        # A bad network still has some on the way.
        time.sleep(0.2)
        counted = recorder.stop()
    Path(result).write_text(
        json.dumps({"sent": sent, "failed": sender.failed, **counted})
    )


if __name__ == "__main__":
    main()
