"""What a WiZ lamp shows and answers."""

import json
import time
from itertools import permutations, product
from pathlib import Path

import numpy as np
import pytest
from colors import DTYPES, captured, frame_of, sent, shown
from hypothesis import given
from hypothesis import strategies as st
from reference.light import Light
from reference.wiz.simulator import (
    INVALID_PARAMS,
    METHOD_NOT_FOUND,
    PARSE_ERROR,
    SECURITY_ERROR,
    Color,
    WizLamp,
    compact,
)

from led_protocols import Frame, WizSender

RECORDING = json.loads(
    (Path(__file__).parent / "reference/wiz/pywizlight.json").read_text("utf-8")
)
#: The key of pywizlight's own tests: 00 11 22 and so on to ff.
KEY = bytes(range(0, 256, 17))
NOW: int = RECORDING["now"]
RED = (255, 0, 0)
DARK: Color = (0, 0, 0)
levels = st.integers(0, 255)
rgb = st.tuples(levels, levels, levels)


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


def packet(
    frame: Frame,
    *,
    run_widths: tuple[int, ...] | None = None,
    min_dimming: int = 10,
    off_for_black: bool = False,
    key: bytes | None = None,
) -> bytes:
    """What a new sender makes of one frame."""
    sender = captured(
        lambda: WizSender(
            "127.0.0.1",
            run_widths=run_widths,
            min_dimming=min_dimming,
            off_for_black=off_for_black,
            key=key,
        )
    )
    assert sender.send(frame)
    [data] = sent(sender)
    return data


def leds_of(data: bytes, lamp: WizLamp) -> list[tuple[int, ...]]:
    lamp.receive(data)
    assert lamp.refused == []
    assert lamp.whites == (0, 0)
    return lamp.leds


@pytest.mark.parametrize("min_dimming", [1, 10])
def test_a_lamp_shows_every_level_exactly(min_dimming: int) -> None:
    for level, lit in product(range(256), product([False, True], repeat=3)):
        color = tuple(level if on else 0 for on in lit)
        if any(color):
            data = packet(bytes(color), min_dimming=min_dimming)
            assert leds_of(data, WizLamp(min_dimming=min_dimming)) == [color]


@pytest.mark.parametrize("color", list(permutations((200, 100, 50))))
def test_no_channel_changes_its_place(color: Color) -> None:
    assert leds_of(packet(bytes(color)), WizLamp()) == [color]
    runs = packet(bytes(color * 2), run_widths=(1, 2))
    assert leds_of(runs, WizLamp(segments=3)) == [color] * 3


@given(
    runs=st.lists(st.tuples(rgb, st.integers(1, 255)), min_size=1, max_size=12),
    segments=st.integers(1, 400),
    is_signed=st.booleans(),
)
def test_runs_cover_their_segments_and_the_rest_stays_dark(
    runs: list[tuple[Color, int]], segments: int, is_signed: bool
) -> None:
    key = KEY if is_signed else None
    data = packet(
        bytes(level for color, _ in runs for level in color),
        run_widths=tuple(width for _, width in runs),
        key=key,
    )
    expected = [color for color, width in runs for _ in range(width)]
    expected += [DARK] * segments
    assert leds_of(data, WizLamp(segments=segments, key=key)) == expected[:segments]
    # One datagram that no network cuts in pieces.
    assert len(data) <= 1200


@pytest.mark.parametrize("dtype", DTYPES)
@pytest.mark.parametrize("runs", range(1, 13))
def test_a_lamp_shows_every_run(runs: int, dtype: str) -> None:
    lamp = WizLamp(segments=runs)
    for number in range(3):
        frame = frame_of(runs, dtype, number)
        data = packet(frame, run_widths=(1,) * runs)
        assert leds_of(data, lamp) == [led[:3] for led in shown(frame)]


@pytest.mark.parametrize("dtype", [name for name in DTYPES if name != "uint8"])
def test_levels_outside_a_byte_are_clamped(dtype: str) -> None:
    frame = np.array([[-7, 300, 12]]).astype(dtype)
    assert leds_of(packet(frame), WizLamp()) == [(0, 255, 12)]


def test_a_strided_frame_is_sent_as_it_reads() -> None:
    frame = np.arange(1, 25, dtype=np.uint8).reshape(8, 3)[::-2]
    data = packet(frame, run_widths=(1,) * 4)
    assert leds_of(data, WizLamp(segments=4)) == [led[:3] for led in shown(frame)]


def test_black_is_the_least_light_of_a_lamp_that_must_stay_on() -> None:
    lamp = WizLamp(hangs_after_off=True)
    lamp.receive(packet(bytes([255, 0, 0])))
    black = packet(bytes(3))
    assert json.loads(black)["params"]["state"] is True
    assert leds_of(black, lamp) == [DARK]  # a tenth of level 1
    assert leds_of(packet(bytes([0, 255, 0])), lamp) == [(0, 255, 0)]


def test_black_switches_a_lamp_off_if_that_is_allowed() -> None:
    lamp = WizLamp()
    lamp.receive(packet(bytes([255, 0, 0])))
    black = packet(bytes(3), off_for_black=True)
    assert json.loads(black)["params"] == {"state": False}
    assert leds_of(black, lamp) == [DARK]
    assert leds_of(packet(bytes([0, 9, 0]), off_for_black=True), lamp) == [(0, 9, 0)]


def test_black_runs_never_switch_a_lamp_off() -> None:
    lamp = WizLamp(segments=2, hangs_after_off=True)
    for frame in (bytes(6), bytes([0, 0, 0, 1, 2, 3])):
        data = packet(frame, run_widths=(1, 1), off_for_black=True)
        assert leds_of(data, lamp) == [tuple(frame[:3]), tuple(frame[3:])]


@given(color=rgb, run_widths=st.sampled_from([None, (3,), (1,) * 12]))
def test_a_signature_fits_the_params_however_a_lamp_reads_them(
    color: Color, run_widths: tuple[int, ...] | None
) -> None:
    """The simulated lamp takes a signature only if it fits the text as it came and
    also the values as any JSON library writes them."""
    frame = bytes(color * (len(run_widths) if run_widths else 1))
    lamp = WizLamp(segments=12 if run_widths else None, key=KEY)
    data = packet(frame, run_widths=run_widths, key=KEY)
    leds_of(data, lamp)
    assert data.decode() == compact(json.loads(data))


def test_another_key_an_old_signature_and_none_are_refused() -> None:
    red = bytes([255, 0, 0])
    signed = packet(red, key=KEY)
    signed_at = json.loads(signed)["params"]["sigTs"]
    assert abs(signed_at - time.time()) < 5
    for data, now in [
        (packet(red, key=bytes(16)), signed_at),
        (signed, signed_at + 60),
        (packet(red), signed_at),
    ]:
        lamp = WizLamp(key=KEY, now=lambda now=now: now)
        lamp.receive(data)
        assert len(lamp.refused) == 1
        assert lamp.leds == [DARK]


def test_a_lamp_that_asks_for_no_signature_takes_one() -> None:
    assert leds_of(packet(bytes([1, 2, 3]), key=KEY), WizLamp()) == [(1, 2, 3)]


@given(data=st.data(), is_signed=st.booleans())
def test_a_broken_request_never_shows_something_else(
    data: st.DataObject, is_signed: bool
) -> None:
    """Checked against the lamp's rules: a signed one shows the picture or nothing."""
    key = KEY if is_signed else None
    good = packet(bytes([200, 100, 50, 1, 2, 3]), run_widths=(1, 1), key=key)
    cut = data.draw(st.integers(0, len(good) - 1))
    lamp = WizLamp(segments=2, key=key)
    lamp.receive(good[:cut])
    assert lamp.leds == [DARK] * 2
    if is_signed:
        changed = bytearray(good)
        changed[cut] ^= data.draw(st.integers(1, 255))
        lamp.receive(bytes(changed))
        assert lamp.leds in ([DARK] * 2, [(200, 100, 50), (1, 2, 3)])
