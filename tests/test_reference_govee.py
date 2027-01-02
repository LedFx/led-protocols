"""What a Govee light shows with a color for each segment."""

import base64
import json

import pytest
from colors import DTYPES, frame_of, shown
from reference.govee.simulator import GoveeLight

from led_protocols.encoders import encode_govee


def message(packet: bytes) -> bytes:
    text = base64.b64encode(packet).decode()
    return json.dumps({"msg": {"cmd": "razer", "data": {"pt": text}}}).encode()


def switched_on(leds: int) -> GoveeLight:
    light = GoveeLight(leds)
    light.receive(message(bytes.fromhex("bb0001b1010a")))
    assert light.switched_on
    return light


@pytest.mark.parametrize("stretch", [False, True])
@pytest.mark.parametrize("dtype", DTYPES)
@pytest.mark.parametrize("pixels", [1, 2, 3, 4, 10, 84, 85, 255])
def test_every_segment_gets_its_color(pixels: int, dtype: str, stretch: bool) -> None:
    light = switched_on(pixels)
    for number in range(3):
        frame = frame_of(pixels, dtype, number)
        light.receive(encode_govee(frame, stretch=stretch))
        assert light.leds == [led[:3] for led in shown(frame)]
        assert light.stretch == stretch
    assert not light.refused


def test_the_simulator_reads_recorded_messages() -> None:
    light = switched_on(10)
    for recorded, colors in (
        ("/wAA" * 10 + "IA==", [(255, 0, 0)] * 10),
        ("mUb/" * 6 + "Rf86" * 4 + "IA==", [(153, 70, 255)] * 6 + [(69, 255, 58)] * 4),
    ):
        text = f'{{"msg":{{"cmd":"razer","data":{{"pt":"uwAgsAEK{recorded}"}}}}}}'
        light.receive(text.encode())
        assert light.leds == colors
        assert light.stretch
    assert not light.refused


def test_our_message_is_the_recorded_one() -> None:
    ours = json.loads(encode_govee(bytes([255, 0, 0] * 10), stretch=True))
    text = "uwAgsAEK" + "/wAA" * 10 + "IA=="
    assert ours == {"msg": {"cmd": "razer", "data": {"pt": text}}}


def test_the_light_has_to_be_switched_on() -> None:
    light = GoveeLight(1)
    light.receive(encode_govee(bytes([1, 2, 3]), stretch=False))
    assert light.leds == [(0, 0, 0)]
    assert light.refused == ["colors while it isn't switched on"]


def test_the_simulator_refuses_broken_packets() -> None:
    light = switched_on(2)
    envelope = json.loads(encode_govee(bytes([1, 2, 3, 4, 5, 6]), stretch=False))
    packet = base64.b64decode(envelope["msg"]["data"]["pt"])
    for at, reason in (
        (0, "no packet"),
        (2, "length"),
        (3, "command 0xb2"),
        (5, "count"),
        (12, "checksum"),
    ):
        broken = bytearray(packet)
        broken[at] ^= 2
        if at < 12:
            broken[12] ^= 2
        light.receive(message(bytes(broken)))
        assert light.refused[-1] == reason
    light.receive(b"{}")
    assert light.refused[-1] == "no message"
    assert light.leds == [(0, 0, 0)] * 2
