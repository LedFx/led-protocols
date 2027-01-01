"""What a strand shows that reads Open Pixel Control."""

import random
import struct
import subprocess
from pathlib import Path

import pytest
from colors import DTYPES, expected, frame_of, sent
from reference.opc.simulator import OpcStrand
from reference.original import build

from led_protocols import OPCSender

OPC = Path(__file__).parent / "reference" / "opc"


def opc(pixels: int, channel: int = 0) -> OPCSender:
    return OPCSender._test_sender(
        pixels, destination="127.0.0.1", port=7890, channel=channel, mode="capture"
    )


def levels_of(strand: OpcStrand) -> bytes:
    return b"".join(bytes(led) for led in strand.leds)


@pytest.mark.parametrize("dtype", DTYPES)
@pytest.mark.parametrize("pixels", [1, 2, 85, 86, 500, 21834])
def test_a_strand_lights_every_led(pixels: int, dtype: str) -> None:
    strand, sender = OpcStrand(pixels), opc(pixels)
    for number in range(3):
        frame = frame_of(pixels, dtype, number)
        sender.send(frame)
        strand.receive(sent(sender)[-1])
        assert levels_of(strand) == expected(frame, "RGB", "None")
    assert not strand.refused


@pytest.mark.parametrize(
    "channel,lit", [(0, True), (1, False), (7, True), (255, False)]
)
def test_a_strand_takes_its_own_channel_and_channel_0(channel: int, lit: bool) -> None:
    strand, sender = OpcStrand(5, channel=7), opc(5, channel)
    sender.send(frame_of(5, "uint8", 1))
    strand.receive(sent(sender)[0])
    assert any(levels_of(strand)) == lit
    assert bool(strand.refused) != lit


def test_a_shorter_frame_leaves_the_other_leds_alone() -> None:
    strand = OpcStrand(5)
    for pixels in (5, 2):
        sender = opc(pixels)
        sender.send(frame_of(pixels, "uint8", pixels))
        strand.receive(sent(sender)[0])
    first, second = (frame_of(pixels, "uint8", pixels) for pixels in (5, 2))
    assert levels_of(strand) == second.tobytes() + first.tobytes()[6:]


@pytest.fixture(scope="module")
def server(tmp_path_factory: pytest.TempPathFactory) -> Path:
    return build([OPC / "shim" / "main.c"], tmp_path_factory.mktemp("opc"))


@pytest.mark.parametrize("seed", range(10))
def test_the_simulator_does_what_the_server_does(server: Path, seed: int) -> None:
    """Messages with other channels, commands and lengths, cut anywhere."""
    chance = random.Random(seed)
    stream = bytearray()
    for number in range(40):
        pixels = chance.choice((1, 2, 50, 300))
        sender = opc(pixels, chance.choice((0, 1, 255)))
        sender.send(frame_of(pixels, "uint8", number))
        message = bytearray(sent(sender)[0])
        if chance.random() < 0.3:
            message[1] = chance.choice((1, 2, 255))
        if chance.random() < 0.3:
            size = chance.randrange(len(message) - 3)
            message[2:] = size.to_bytes(2, "big") + message[4 : 4 + size]
        stream += message
    strand, commands = OpcStrand(300), bytearray()
    while stream:
        size = chance.choice((1, 3, 4, 100, 1400))
        piece = bytes(stream[:size])
        del stream[:size]
        strand.receive(piece)
        commands += struct.pack("<H", len(piece)) + piece
    answer = subprocess.run(
        [server], input=commands, capture_output=True, check=True, timeout=60
    )
    messages = [f"{channel} {pixels.hex()}" for channel, pixels in strand.messages]
    assert messages == answer.stdout.decode().splitlines()
    assert len(messages) > 20
