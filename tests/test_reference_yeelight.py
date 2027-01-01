"""The simulated Yeelight lamp, against the maker's client and the specification."""

import itertools
import json
from pathlib import Path
from typing import TypedDict

import pytest
from hypothesis import given
from hypothesis import strategies as st
from reference.yeelight.simulator import YeelightLamp, YeelightMusic

ALL_METHODS = (
    "set_power set_bright set_rgb set_scene bg_set_power bg_set_bright bg_set_rgb"
    " bg_set_scene udp_sess_new udp_sess_keep_alive"
)


class Step(TypedDict, total=False):
    """What the maker's client was told, what it sent, and what it then knew."""

    do: str
    sent: str
    value: int
    type: int
    token: str


class Recording(TypedDict):
    commit: str
    lamps: dict[str, list[Step]]


def recorded() -> dict[str, list[Step]]:
    path = Path(__file__).parent / "reference" / "yeelight" / "recording.json"
    recording: Recording = json.loads(path.read_text(encoding="utf-8"))
    return recording["lamps"]


def message(
    method: str, params: list[object], token: str | None = None, number: object = 1
) -> bytes:
    content = {"id": number, "method": method, "params": params}
    if token is not None:
        content["token"] = token
    return json.dumps(content).encode() + b"\r\n"


def open_session(lamp: YeelightLamp) -> str:
    lamp.receive(message("udp_sess_new", []))
    return str(json.loads(lamp.answers.pop())["params"]["token"])


@pytest.mark.parametrize("name", recorded())
def test_it_understands_the_makers_client_and_is_understood(name: str) -> None:
    """Each message the client sent is taken, and each answer was recorded as the
    client took it: the token, and a keep-alive that sets its count back to 0."""
    first, *steps = recorded()[name]
    command, support = first["do"].split(maxsplit=1)
    assert command == "support"
    seconds = itertools.count()
    lamp = YeelightLamp(support, now=lambda: float(next(seconds)))
    brightness, color, answers = 100, 0xFFFFFF, 0
    for step in steps:
        command, *values = step["do"].split()
        if command == "answer":
            assert lamp.answers.pop(0).decode() == values[0]
            assert step["token"] in values[0]
            assert step["value"] == 0
            answers += 1
            continue
        if "sent" not in step:
            assert command == "off"  # it was off already
            continue
        lamp.receive(step["sent"].encode())
        shown = lamp.leds[-1]
        if command == "scene":
            color = int(values[0])
            if "set_scene" in step["sent"]:
                brightness = int(values[1])
        elif command == "bright":
            brightness = int(values[0])
        if command == "off":
            assert shown == (0, 0, 0)
        elif command == "scene" and "set_power" not in step["sent"]:
            levels = color.to_bytes(3, "big")
            full = [level / max(levels) * 255 for level in levels]
            assert shown == tuple(round(level * brightness / 100) for level in full)
    assert answers == 9
    assert lamp.answers == []
    assert lamp.refused == []


@pytest.mark.parametrize(
    ("method", "params", "shown"),
    [
        ("set_scene", ["color", 65280, 70], (0, 178, 0)),
        ("set_rgb", [255, "smooth", 500], (0, 0, 255)),
        ("set_bright", [50, "smooth", 500], (128, 128, 128)),
        ("set_power", ["on", "smooth", 500], (255, 255, 255)),
        ("set_power", ["off", "smooth", 500], (0, 0, 0)),
    ],
)
def test_the_examples_of_the_specification(
    method: str, params: list[object], shown: tuple[int, ...]
) -> None:
    lamp = YeelightLamp(ALL_METHODS)
    token = open_session(lamp)
    lamp.receive(message(method, params, token))
    lamp.receive(message("bg_" + method, params, token))
    assert lamp.leds == [shown, shown]
    assert lamp.refused == []
    assert lamp.answers == []


@pytest.mark.parametrize(
    ("method", "params"),
    [
        ("set_scene", ["color", 65280]),
        ("set_scene", ["color", 65280, 70, 0]),
        ("set_scene", ["color", 65280, 0]),
        ("set_scene", ["color", 65280, 101]),
        ("set_scene", ["color", 0x1000000, 70]),
        ("set_scene", ["color", "65280", 70]),
        ("set_scene", ["color", True, 70]),
        ("set_scene", ["color", 65280, 70, "sudden", 0]),
        ("set_scene", ["color", 65280, 70, 29, "smooth"]),
        ("set_rgb", [65280]),
        ("set_rgb", [-1, "sudden", 0]),
        ("set_rgb", [65280, "slow", 0]),
        ("set_bright", [0, "sudden", 0]),
        ("set_power", []),
        ("set_power", ["dim", "sudden", 0]),
        ("set_hsv", [255, 45, "smooth", 500]),
        ("udp_sess_keep_alive", ["keepalive_interval", "10"]),
    ],
)
def test_it_refuses_what_the_specification_does_not_have(
    method: str, params: list[object]
) -> None:
    lamp = YeelightLamp(ALL_METHODS)
    token = open_session(lamp)
    before = lamp.leds
    lamp.receive(message(method, params, token))
    assert len(lamp.refused) == 1
    assert lamp.leds == before
    assert lamp.answers == []


def test_it_takes_a_color_or_a_brightness_only_while_it_is_on() -> None:
    lamp = YeelightLamp(ALL_METHODS, is_on=False)
    token = open_session(lamp)
    lamp.receive(message("set_rgb", [255, "sudden", 0], token))
    lamp.receive(message("set_bright", [50, "sudden", 0], token))
    assert lamp.refused == ["only accepted while the light is on"] * 2
    lamp.receive(message("set_scene", ["color", 255, 100], token))
    assert lamp.leds == [(0, 0, 255), (0, 0, 0)]


def test_a_fifth_session_replaces_the_oldest() -> None:
    lamp = YeelightLamp(ALL_METHODS)
    tokens = [open_session(lamp) for _ in range(5)]
    assert len(set(tokens)) == 5
    for token in tokens:
        lamp.receive(message("udp_sess_keep_alive", ["keeplive_interval", "10"], token))
    assert lamp.refused == ["no session has this token"]
    assert len(lamp.answers) == 4


def test_a_token_is_only_for_the_socket_that_asked() -> None:
    lamp = YeelightLamp(ALL_METHODS)
    lamp.receive_from(message("udp_sess_new", []), ("192.0.2.2", 1))
    token = json.loads(lamp.answers.pop())["params"]["token"]
    scene = message("set_scene", ["color", 255, 100], token)
    lamp.receive_from(scene, ("192.0.2.2", 2))
    assert lamp.refused == ["the token is of another socket"]
    lamp.receive_from(scene, ("192.0.2.2", 1))
    assert lamp.leds[0] == (0, 0, 255)


def test_a_session_ends_without_a_keep_alive() -> None:
    clock = 0.0
    lamp = YeelightLamp(ALL_METHODS, now=lambda: clock)
    token = open_session(lamp)
    scene = message("set_scene", ["color", 255, 100], token)
    clock = 40.0
    lamp.receive(scene)
    lamp.receive(message("udp_sess_keep_alive", ["keeplive_interval", "10"], token))
    clock = 80.0
    lamp.receive(scene)
    assert lamp.refused == []
    clock = 80.1
    lamp.receive(scene)
    assert lamp.refused == ["the session has ended"]


def test_it_takes_thirty_messages_a_second() -> None:
    clock = 0.0
    lamp = YeelightLamp(ALL_METHODS, now=lambda: clock)
    token = open_session(lamp)
    clock = 1.0
    for _ in range(31):
        lamp.receive(message("set_scene", ["color", 255, 100], token))
    assert lamp.refused == ["too many messages"]


@given(st.binary() | st.binary().map(lambda data: data + b"\r\n"))
def test_noise_changes_nothing(data: bytes) -> None:
    lamp = YeelightLamp(ALL_METHODS)
    before = lamp.leds
    lamp.receive(data)
    assert len(lamp.refused) == 1
    assert lamp.leds == before


def test_a_message_that_is_cut_short_changes_nothing() -> None:
    clock = 0.0
    lamp = YeelightLamp(ALL_METHODS, now=lambda: clock)
    whole = message("set_scene", ["color", 255, 50], open_session(lamp))
    before = lamp.leds
    for size in range(len(whole)):
        clock += 0.04
        lamp.receive(whole[:size])
    assert len(lamp.refused) == len(whole)
    assert lamp.leds == before
    clock += 1
    lamp.receive(whole)
    assert lamp.leds != before


@given(st.integers(1, 40))
def test_the_music_mode_takes_lines_in_any_pieces(size: int) -> None:
    lamp = YeelightLamp(ALL_METHODS)
    music = YeelightMusic(lamp)
    lines = b"".join(message("set_scene", ["color", 255, n]) for n in range(1, 101))
    for start in range(0, len(lines), size):
        music.receive(lines[start : start + size])
    assert music.leds[0] == (0, 0, 255)
    assert music.refused == []


def test_the_music_mode_ends_when_the_lamp_goes_off() -> None:
    music = YeelightMusic(YeelightLamp(ALL_METHODS))
    music.receive(message("set_power", ["off", "sudden", 0]))
    music.receive(message("set_scene", ["color", 255, 100]))
    assert music.refused == ["the connection is closed"]
    assert music.leds[0] == (0, 0, 0)
