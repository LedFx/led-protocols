"""What a WiZ lamp shows and answers."""

import json
from pathlib import Path

import pytest
from reference.light import Light
from reference.wiz.simulator import (
    INVALID_PARAMS,
    METHOD_NOT_FOUND,
    PARSE_ERROR,
    SECURITY_ERROR,
    WizLamp,
    compact,
)

RECORDING = json.loads(
    (Path(__file__).parent / "reference/wiz/pywizlight.json").read_text("utf-8")
)
#: The key of pywizlight's own tests: 00 11 22 and so on to ff.
KEY = bytes(range(0, 256, 17))
NOW: int = RECORDING["now"]
RED = (255, 0, 0)
DARK = (0, 0, 0)


def set_pilot(params: object) -> bytes:
    return compact({"method": "setPilot", "params": params}).encode()


def steps(*each: list[int]) -> dict[str, object]:
    return {
        "sceneId": 258,
        "elm": {"modifier": 100, "support": 17, "steps": list(each)},
    }


def step(r: int, g: int, b: int, brightness: int = 100, width: int = 1) -> list[int]:
    return [0, r, g, b, 0, 0, 0, brightness, 0, 0, 0, 0, width]


def code(lamp: WizLamp, data: bytes) -> int | None:
    """The number of the error that the lamp answers with, or None for a yes."""
    lamp.receive(data)
    answer = json.loads(lamp.answers[-1])
    if "result" in answer:
        assert answer["result"]["success"] is True
        return None
    return answer["error"]["code"]


def test_it_is_a_light() -> None:
    light: Light = WizLamp()
    assert light.leds == [DARK]


@pytest.mark.parametrize(
    "exchange",
    RECORDING["exchanges"],
    ids=lambda e: f"{e['name']}{', signed lamp' if e['signed'] else ''}",
)
def test_it_answers_as_pywizlights_lamps_do(exchange: dict[str, object]) -> None:
    signed = bool(exchange["signed"])
    lamp = WizLamp(segments=18, key=KEY if signed else None, now=lambda: NOW)
    lamp.receive(str(exchange["sent"]).encode())
    assert json.loads(lamp.answers[0]) == exchange["answer"]


@pytest.mark.parametrize(
    ("name", "leds"),
    [
        ("red", [RED] * 18),
        ("orange at half", [(128, 50, 0)] * 18),
        ("off", [DARK] * 18),
        (
            "three runs of a floor light",
            [(255, 132, 0)] * 6 + [(187, 0, 255)] * 6 + [(74, 128, 0)] * 6,
        ),
        ("a dark run", [DARK] * 17 + [(0, 0, 255)]),
    ],
)
def test_it_shows_what_pywizlight_was_asked_for(
    name: str, leds: list[tuple[int, ...]]
) -> None:
    for exchange in RECORDING["exchanges"]:
        if exchange["name"] == name:
            key = KEY if exchange["signed"] else None
            lamp = WizLamp(segments=18, key=key, now=lambda: NOW)
            lamp.receive(exchange["sent"].encode())
            assert lamp.leds == leds


def test_twelve_steps_are_taken_and_thirteen_refused() -> None:
    """Seen on an RGBIC strip and on a floor light, firmware 1.38.0."""
    lamp = WizLamp(segments=17)
    assert code(lamp, set_pilot(steps(*[step(1, 2, 3)] * 12))) is None
    # Segments after the last step stay dark.
    assert lamp.leds == [(1, 2, 3)] * 12 + [DARK] * 5
    assert code(lamp, set_pilot(steps(*[step(4, 5, 6)] * 13))) == INVALID_PARAMS
    assert code(lamp, set_pilot(steps())) == INVALID_PARAMS
    assert lamp.leds == [(1, 2, 3)] * 12 + [DARK] * 5


def test_a_brightness_keeps_the_segments_and_a_color_replaces_them() -> None:
    """Seen on a floor light, firmware 1.38.0."""
    lamp = WizLamp(segments=2)
    assert code(lamp, set_pilot(steps(step(200, 0, 0), step(0, 100, 0)))) is None
    assert code(lamp, set_pilot({"dimming": 50})) is None
    assert lamp.leds == [(100, 0, 0), (0, 50, 0)]
    assert code(lamp, set_pilot({"r": 0, "g": 0, "b": 200})) is None
    assert lamp.leds == [(0, 0, 100)] * 2


def test_a_saved_mode_wins_over_the_steps() -> None:
    """Seen on an RGBIC strip, firmware 1.38.0: it says yes all the same."""
    lamp = WizLamp(segments=2, saved_modes={258: (9, 8, 7)})
    assert code(lamp, set_pilot(steps(step(200, 0, 0, width=2)))) is None
    assert lamp.leds == [(9, 8, 7)] * 2


def test_a_lamp_without_segments_goes_dark_on_steps() -> None:
    """Reported, without a model: it says yes all the same."""
    lamp = WizLamp()
    assert code(lamp, set_pilot({"r": 255, "g": 0, "b": 0})) is None
    assert lamp.leds == [RED]
    assert code(lamp, set_pilot(steps(step(200, 0, 0)))) is None
    assert lamp.leds == [DARK]


@pytest.mark.parametrize(
    "params",
    [
        {"r": 0, "g": 0, "b": 0, "dimming": 100},
        {"r": 0, "g": 0, "b": 0, "c": 0, "w": 0},
        {"r": 256, "g": 0, "b": 0},
        {"r": -1, "g": 0, "b": 0},
        {"r": 1.5, "g": 0, "b": 0},
        {"r": True, "g": 0, "b": 0},
        {"r": 1, "g": 0},
        {"r": 1, "g": 0, "b": 0, "dimming": 9},
        {"r": 1, "g": 0, "b": 0, "dimming": 101},
        {"state": 1},
        {"sceneId": 258},
        {"sceneId": 258, "r": 1, "g": 1, "b": 1},
        {"volume": 11},
        {},
        [],
    ],
)
def test_it_refuses_params_it_cannot_show(params: object) -> None:
    lamp = WizLamp()
    assert code(lamp, set_pilot({"r": 255, "g": 0, "b": 0})) is None
    assert code(lamp, set_pilot(params)) == INVALID_PARAMS
    assert lamp.leds == [RED]
    assert len(lamp.refused) == 1


def test_it_refuses_what_is_no_request() -> None:
    lamp = WizLamp()
    assert code(lamp, b"{") == PARSE_ERROR
    assert code(lamp, b"\xff") == PARSE_ERROR
    assert code(lamp, b'{"method":"setPilots","params":{}}') == METHOD_NOT_FOUND


def test_a_signature_covers_compact_params_only() -> None:
    signed = next(
        e["sent"]
        for e in RECORDING["exchanges"]
        if e["name"] == "red" and "hmac" in e["sent"]
    )
    lamp = WizLamp(key=KEY, now=lambda: NOW)
    assert code(lamp, signed.encode()) is None
    assert code(lamp, signed.replace('"r":', '"r": ').encode()) == SECURITY_ERROR


def test_it_takes_thirty_frames_a_second() -> None:
    now = 0.0
    lamp = WizLamp(now=lambda: now)
    red = set_pilot({"r": 255, "g": 0, "b": 0})
    for frame in range(90):
        now = frame / 30
        lamp.receive(red)
    assert lamp.refused == []
    lamp.receive(red)
    assert len(lamp.refused) == 1


def test_firmware_1_39_1_hangs_after_an_off() -> None:
    lamp = WizLamp(hangs_after_off=True)
    assert code(lamp, set_pilot({"state": False})) is None
    lamp.receive(set_pilot({"r": 255, "g": 0, "b": 0}))
    assert len(lamp.answers) == 1
    assert lamp.leds == [DARK]
