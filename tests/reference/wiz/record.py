"""Record what pywizlight sends, and what its simulated lamps answer.

    git clone https://github.com/sbidy/pywizlight PATH
    git -C PATH checkout e5a45481383e785b39e8c4603fbd7164e15124ec
    uv run --locked --group dev python -I tests/reference/wiz/record.py PATH

This writes pywizlight.json again, the same every time.
"""

import importlib
import json
import sys
import time
from pathlib import Path
from types import ModuleType

#: The key of pywizlight's own tests: 00 11 22 and so on to ff.
KEY = bytes(range(0, 256, 17))
OTHER_KEY = bytes(16)
NOW = 1790441723
HERE = Path(__file__).parent

Message = dict[str, object]
Colors = list[tuple[tuple[int, int, int], int, int]]


class Wire:
    """Stands in for the lamp's socket."""

    def __init__(self) -> None:
        self.sent: list[bytes] = []

    def sendto(self, data: bytes, _: object) -> None:
        self.sent.append(data)


class Recorder:
    def __init__(self, checkout: str) -> None:
        sys.path.insert(0, checkout)
        load = importlib.import_module
        self.pywizlight: ModuleType = load("pywizlight")
        self.segments: ModuleType = load("pywizlight.segments")
        self.utils: ModuleType = load("pywizlight.utils")
        fake_bulb = load("pywizlight.tests.fake_bulb")
        # Their simulated lamp for firmware that takes signed requests only.
        signing = load("pywizlight.tests.test_signing")
        self.signed_lamp = signing.SignedBulb()
        self.signed_lamp.transport = self.signed_wire = Wire()
        self.open_lamp = fake_bulb.BulbUDPRequestHandler()
        self.open_lamp.pilot_state = fake_bulb.get_initial_pilot()
        self.open_lamp.transport = self.open_wire = Wire()
        self.exchanges: list[dict[str, object]] = []

    def one_color(self, rgb: tuple[int, int, int], brightness: int) -> Message:
        pilot = self.pywizlight.PilotBuilder(rgb=rgb, brightness=brightness)
        return pilot.set_pilot_message(state=True)

    def runs(self, colors: Colors) -> Message:
        steps = [self.segments.SegmentStep(*color) for color in colors]
        pilot = self.pywizlight.PilotBuilder(segments=steps, brightness=255)
        return pilot.set_pilot_message(state=True)

    def signed(self, message: Message, key: bytes = KEY, age: int = 0) -> Message:
        return self.utils.sign_request(message, key, NOW - age)

    def exchange(self, name: str, message: Message, signed: bool) -> None:
        sent = self.utils.to_wiz_json(message)
        if signed:
            self.signed_lamp.datagram_received(sent.encode(), None)
            answer = self.signed_wire.sent.pop()
        else:
            self.open_lamp.handle(sent.encode(), None)
            answer = self.open_wire.sent.pop()
        self.exchanges.append(
            {
                "name": name,
                "signed": signed,
                "sent": sent,
                "answer": json.loads(answer),
            }
        )


def record(checkout: str) -> list[dict[str, object]]:
    recorder = Recorder(checkout)
    colors = {
        "red": recorder.one_color((255, 0, 0), 255),
        "orange at half": recorder.one_color((255, 100, 0), 128),
        "off": recorder.pywizlight.PilotBuilder().set_pilot_message(state=False),
    }
    segments = {
        "three runs of a floor light": recorder.runs(
            [((255, 132, 0), 6, 100), ((187, 0, 255), 6, 100), ((149, 255, 0), 6, 50)]
        ),
        "twelve runs": recorder.runs(
            [((i * 20, 255 - i * 20, 7), 1 + i % 2, 100 - i) for i in range(12)]
        ),
        "a dark run": recorder.runs([((9, 9, 9), 17, 0), ((0, 0, 255), 1, 100)]),
    }
    for name, message in (colors | segments).items():
        recorder.exchange(name, message, signed=False)
        recorder.exchange(name, recorder.signed(message), signed=True)

    red = colors["red"]
    recorder.exchange("not signed", red, signed=True)
    recorder.exchange("another key", recorder.signed(red, OTHER_KEY), signed=True)
    recorder.exchange("30 seconds old", recorder.signed(red, age=30), signed=True)
    recorder.exchange("31 seconds old", recorder.signed(red, age=31), signed=True)
    recorder.exchange("from the future", recorder.signed(red, age=-60), signed=True)
    changed = recorder.signed(red)
    params = changed["params"]
    assert isinstance(params, dict)
    params["g"] = 1
    recorder.exchange("changed on the way", changed, signed=True)
    return recorder.exchanges


if __name__ == "__main__":
    time.time = lambda: float(NOW)
    exchanges = record(sys.argv[1])
    text = json.dumps({"now": NOW, "exchanges": exchanges}, indent=1)
    (HERE / "pywizlight.json").write_text(text + "\n", encoding="utf-8")
