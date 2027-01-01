"""What Nanoleaf panels show, read after their maker's document."""

import pytest
from colors import DTYPES, frame_of, sent, shown
from reference.nanoleaf.simulator import NanoleafPanels

from led_protocols import NanoleafSender
from led_protocols.encoders import encode_nanoleaf_anim_data


def nanoleaf(version: int, panel_ids: tuple[int, ...]) -> NanoleafSender:
    return NanoleafSender._test_sender(
        destination="127.0.0.1",
        port=60222,
        version=version,
        panel_ids=panel_ids,
        mode="capture",
    )


@pytest.mark.parametrize("dtype", DTYPES)
@pytest.mark.parametrize(
    "version,panels", [(1, 1), (1, 30), (1, 255), (2, 1), (2, 255), (2, 300), (2, 8188)]
)
def test_every_panel_gets_its_color(version: int, panels: int, dtype: str) -> None:
    step = 8 if version == 2 else 1
    ids = tuple(reversed(range(0, panels * step, step)))
    light, sender = NanoleafPanels(version, ids), nanoleaf(version, ids)
    for number in range(3):
        frame = frame_of(panels, dtype, number)
        sender.send(frame)
        light.receive(sent(sender)[-1])
        assert light.leds == [led[:3] for led in shown(frame)]
    # Version 1 fades for a tenth of a second, version 2 changes at once.
    assert set(light.transitions.values()) == {2 - version}
    assert not light.refused


@pytest.mark.parametrize("dtype", DTYPES)
@pytest.mark.parametrize("version,panels", [(1, 1), (1, 255), (2, 1), (2, 400)])
def test_an_effect_sets_every_panel(version: int, panels: int, dtype: str) -> None:
    ids = tuple(range(panels))[::-1]
    light = NanoleafPanels(version, ids)
    frame = frame_of(panels, dtype)
    light.receive_effect(encode_nanoleaf_anim_data(frame, version, ids))
    assert light.leds == [led[:3] for led in shown(frame)]
    assert set(light.transitions.values()) == {0}
    assert not light.refused


STREAM_1 = bytes(
    [3, 123, 1, 255, 0, 0, 0, 9, 223, 1, 0, 255, 0, 0, 24, 67, 1, 0, 0, 255, 0, 32]
)
STREAM_2 = bytes.fromhex(
    "0003 0176 ff00ff00 000c 028b ffff0000 0080 00eb 00ffff00 01c3"
)
EFFECT = "3 82 1 255 0 255 0 20 60 1 0 255 255 0 20 118 1 0 0 0 0 20"


def test_the_simulator_reads_the_examples_of_the_document() -> None:
    light = NanoleafPanels(1, [123, 223, 67])
    light.receive(STREAM_1)
    assert light.panels == {123: (255, 0, 0), 223: (0, 255, 0), 67: (0, 0, 255)}
    assert light.transitions == {123: 9, 223: 24, 67: 32}

    canvas = NanoleafPanels(2, [374, 651, 235])
    canvas.receive(STREAM_2)
    assert canvas.panels == {374: (255, 0, 255), 651: (255, 255, 0), 235: (0, 255, 255)}
    assert canvas.transitions == {374: 12, 651: 128, 235: 451}

    static = NanoleafPanels(1, [82, 60, 118])
    static.receive_effect(EFFECT)
    assert static.panels == {82: (255, 0, 255), 60: (0, 255, 255), 118: (0, 0, 0)}
    assert static.transitions == {82: 20, 60: 20, 118: 20}
    assert not light.refused + canvas.refused + static.refused


def test_our_packets_are_the_examples_but_for_the_time() -> None:
    first = nanoleaf(1, (123, 223, 67))
    first.send(bytes([255, 0, 0, 0, 255, 0, 0, 0, 255]))
    example = bytearray(STREAM_1)
    example[7::7] = bytes([1, 1, 1])
    assert sent(first) == [example]

    second = nanoleaf(2, (374, 651, 235))
    colors = bytes([255, 0, 255, 255, 255, 0, 0, 255, 255])
    second.send(colors)
    example = bytearray(STREAM_2)
    example[8::8] = bytes(3)
    example[9::8] = bytes(3)
    assert sent(second) == [example]

    effect = encode_nanoleaf_anim_data(
        bytes([255, 0, 255, 0, 255, 255, 0, 0, 0]), 1, (82, 60, 118)
    )
    assert effect == EFFECT.replace("0 20", "0 0")


@pytest.mark.parametrize("version", [1, 2])
def test_the_simulator_refuses_broken_packets(version: int) -> None:
    light, sender = NanoleafPanels(version, (1, 2)), nanoleaf(version, (1, 3))
    sender.send(bytes([1, 2, 3, 4, 5, 6]))
    packet = sent(sender)[0]
    for broken in (b"", packet[:-1], packet + b"\0"):
        light.receive(broken)
    assert light.refused == ["length"] * 3
    light.receive(packet)
    assert light.refused[3:] == ["panel 3"]
    assert light.leds == [(1, 2, 3), (0, 0, 0)]
    for broken in ("", "1 2 1 9 9 9 0", "1 2 1 9 9 9 0 0 0", "1 2 1 9 x 9 0 0"):
        light.receive_effect(broken)
    light.receive_effect("1 2 0")
    assert light.refused[4:] == ["length"] * 4 + ["no frame"]


def test_version_1_has_one_frame_for_each_panel() -> None:
    light = NanoleafPanels(1, (123, 223, 67))
    light.receive(STREAM_1[:2] + b"\2" + STREAM_1[3:])
    assert light.refused == ["2 frames"]
    assert light.leds == [(0, 0, 0), (0, 255, 0), (0, 0, 255)]
