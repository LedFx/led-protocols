"""What a WLED light shows of DDP, E1.31, Art-Net and UDP realtime."""

import random
import struct
import subprocess
from itertools import product
from pathlib import Path
from typing import get_args

import numpy as np
import pytest
from colors import (
    CLOCK,
    DTYPES,
    ORDERS,
    WHITE_MODES,
    WHITES,
    captured,
    frame_of,
    send_at,
    sent,
    shown,
)
from numpy.typing import NDArray
from reference.original import build
from reference.wled.simulator import (
    ART_NET_PORT,
    DDP_PORT,
    MODE_ART_NET,
    MODE_DDP,
    MODE_E131,
    MODE_UDP,
    MULTIPLE_DRGB,
    MULTIPLE_RGB,
    MULTIPLE_RGBW,
    OWN_COLOR,
    RAW_PORT,
    REALTIME_PORT,
    SACN_PORT,
    SERIAL_PORT,
    SINGLE_DRGB,
    SINGLE_RGB,
    Wled,
)

from led_protocols import ArtNetSender, DDPSender, E131Sender, UDPRealtimeSender
from led_protocols._sender import ColorOrder
from led_protocols.encoders import encode_adalight
from led_protocols.udp_realtime import PacketType

ORIGINAL = Path(__file__).parent / "reference" / "wled" / "original"
SHIM = Path(__file__).parent / "reference" / "wled" / "shim"
DARK = (0, 0, 0, 0)


def show(light: Wled, packets: list[bytes]) -> list[tuple[int, ...]]:
    """What the light shows once it had the time to show it."""
    for packet in packets:
        light.receive(packet)
    light.wait(0.016)
    return light.leds


def ddp(
    pixels: int, order: ColorOrder = "RGB", white: str = "None", to: int = 1
) -> DDPSender:
    return captured(
        lambda: DDPSender(
            "127.0.0.1",
            pixels,
            destination_id=to,
            color_order=order,
            white_mode=WHITE_MODES[white],
        )
    )


def realtime(
    pixels: int,
    packet_type: PacketType,
    order: ColorOrder = "RGB",
    white: str = "None",
    timeout: int = 2,
    skip_unchanged: bool = True,
) -> UDPRealtimeSender:
    return captured(
        lambda: UDPRealtimeSender(
            "127.0.0.1",
            pixels,
            packet_type=packet_type,
            timeout=timeout,
            skip_unchanged=skip_unchanged,
            color_order=order,
            white_mode=WHITE_MODES[white],
        )
    )


def sacn(
    pixels: int,
    order: ColorOrder = "RGB",
    white: str = "None",
    *,
    universe: int = 1,
    size: int = 510,
    start: int = 1,
    priority: int = 100,
    sync_universe: int | None = None,
) -> E131Sender:
    return captured(
        lambda: E131Sender(
            "127.0.0.1",
            pixels,
            universe=universe,
            universe_size=size,
            start_channel=start,
            color_order=order,
            white_mode=WHITE_MODES[white],
            priority=priority,
            sync_universe=sync_universe,
        )
    )


def art_net(
    pixels: int,
    order: ColorOrder = "RGB",
    white: str = "None",
    size: int = 510,
    start: int = 1,
    before: bytes = b"",
    sync: bool = False,
    universe: int = 1,
) -> ArtNetSender:
    return captured(
        lambda: ArtNetSender(
            "127.0.0.1",
            pixels,
            port=ART_NET_PORT,
            universe=universe,
            universe_size=size,
            start_channel=start,
            pre_amble=before,
            color_order=order,
            white_mode=WHITE_MODES[white],
            sync=sync,
        )
    )


# DDP


@pytest.mark.parametrize("dtype", DTYPES)
@pytest.mark.parametrize("pixels", [1, 5, 360, 361, 480, 481, 1000])
def test_ddp_lights_every_led(pixels: int, dtype: str) -> None:
    frame = frame_of(pixels, dtype)
    for order, white in product(ORDERS, WHITES):
        light = Wled(pixels, port=DDP_PORT, skip_out_of_sequence=True)
        sender = ddp(pixels, order, white)
        sender.send(frame)
        assert show(light, sent(sender)) == shown(frame, order, white)
        assert light.mode == MODE_DDP and not light.refused


def test_no_frame_of_ddp_is_out_of_sequence() -> None:
    light = Wled(1000, port=DDP_PORT, skip_out_of_sequence=True)
    sender = ddp(1000)
    for number in range(40):
        frame = frame_of(1000, "uint8", number)
        sender.send(frame)
        assert show(light, sent(sender)[-3:]) == shown(frame)
    assert not light.refused


def test_ddp_shows_a_frame_only_when_it_is_whole() -> None:
    light = Wled(1000, port=DDP_PORT)
    sender = ddp(1000)
    first, second = frame_of(1000, "uint8"), frame_of(1000, "uint8", 5)
    sender.send(first)
    sender.send(second)
    packets = sent(sender)
    show(light, packets[:3])
    assert show(light, packets[3:5]) == shown(first)
    assert show(light, packets[5:]) == shown(second)


def test_a_late_ddp_packet_changes_nothing() -> None:
    light = Wled(10, port=DDP_PORT, skip_out_of_sequence=True)
    sender = ddp(10)
    for number in range(3):
        sender.send(frame_of(10, "uint8", number))
    first, second, third = sent(sender)
    assert show(light, [first, third, second]) == shown(frame_of(10, "uint8", 2))
    assert len(light.refused) == 1 and "sequence" in light.refused[0]


@pytest.mark.parametrize("identifier", [1, 2, 200, 255])
def test_wled_takes_ddp_for_any_display(identifier: int) -> None:
    light = Wled(5, port=DDP_PORT)
    sender = ddp(5, to=identifier)
    sender.send(frame_of(5, "uint8"))
    assert show(light, sent(sender)) == shown(frame_of(5, "uint8"))


@pytest.mark.parametrize("identifier", [246, 250, 251])
def test_wled_ignores_the_ddp_ids_of_control_config_and_status(identifier: int) -> None:
    light = Wled(5, port=DDP_PORT)
    sender = ddp(5, to=identifier)
    sender.send(frame_of(5, "uint8"))
    assert show(light, sent(sender)) == [OWN_COLOR] * 5
    assert light.refused == [f"DDP: destination {identifier}"]


@pytest.mark.parametrize("flags", [0x43, 0x45, 0x48])
def test_wled_refuses_ddp_that_isnt_a_picture(flags: int) -> None:
    light = Wled(5, port=DDP_PORT)
    sender = ddp(5)
    sender.send(bytes(15))
    [packet] = sent(sender)
    assert show(light, [bytes([flags]) + packet[1:]]) == [OWN_COLOR] * 5
    assert show(light, [packet[:-1], packet[:9]]) == [OWN_COLOR] * 5
    assert len(light.refused) == 3


# UDP realtime


@pytest.mark.parametrize("dtype", DTYPES)
@pytest.mark.parametrize(
    "packet_type,pixels",
    [
        ("DRGB", 1),
        ("DRGB", 486),
        ("DRGB", 487),
        ("WARLS", 1),
        ("WARLS", 255),
        ("WARLS", 256),
        ("DRGBW", 365),
        ("DNRGB", 1),
        ("DNRGB", 486),
        ("DNRGB", 487),
        ("DNRGB", 1500),
        ("adaptive_smallest", 255),
        ("adaptive_smallest", 1000),
    ],
)
def test_realtime_lights_every_led(
    packet_type: PacketType, pixels: int, dtype: str
) -> None:
    frame = frame_of(pixels, dtype)
    for order, white in product(ORDERS, WHITES):
        light = Wled(pixels)
        sender = realtime(pixels, packet_type, order, white)
        sender.send(frame)
        assert show(light, sent(sender)) == shown(frame, order)
        assert light.mode == MODE_UDP and not light.refused


@pytest.mark.parametrize("dtype", DTYPES)
@pytest.mark.parametrize("pixels", [1, 5, 364])
def test_drgbw_lights_the_white_leds(pixels: int, dtype: str) -> None:
    frame = frame_of(pixels, dtype)
    for order, white in product(ORDERS, WHITES):
        light = Wled(pixels)
        sender = realtime(pixels, "DRGBW", order, white)
        sender.send(frame)
        assert show(light, sent(sender)) == shown(frame, order, white)


@pytest.mark.parametrize("packet_type", ["WARLS", "adaptive_smallest", "DNRGB"])
@pytest.mark.parametrize("skip_unchanged", [False, True])
def test_the_light_follows_changes_of_a_few_leds(
    packet_type: PacketType, skip_unchanged: bool
) -> None:
    rng = np.random.default_rng(7)
    light = Wled(200)
    sender = realtime(200, packet_type, "GRB", skip_unchanged=skip_unchanged)
    frame = rng.integers(0, 256, (200, 3), dtype=np.uint8)
    for number in range(60):
        changed = rng.random(200) < rng.choice([0, 0.02, 0.5, 1])
        frame[changed] = rng.integers(0, 256, (changed.sum(), 3))
        before = len(sent(sender))
        send_at(sender, frame, number / 60)
        assert show(light, sent(sender)[before:]) == shown(frame, "GRB")


@pytest.mark.parametrize("pixels", [1, 170, 486])
def test_raw_rgb_lights_every_led(pixels: int) -> None:
    light = Wled(pixels, port=RAW_PORT)
    sender = realtime(pixels, "RGB (HyperHDR)", "BGR")
    sender.send(frame_of(pixels, "uint8"))
    assert show(light, sent(sender)) == shown(frame_of(pixels, "uint8"), "BGR")


def test_wled_reads_486_leds_of_a_raw_rgb_packet() -> None:
    """HyperHDR shows all 500. WLED on an ESP32 reads only 1460 bytes."""
    light = Wled(500)
    before, frame = frame_of(500, "uint8", 9), frame_of(500, "uint8")
    sender = realtime(500, "DNRGB")
    sender.send(before)
    assert show(light, sent(sender)) == shown(before)

    sender = realtime(500, "RGB (HyperHDR)")
    sender.send(frame)
    for packet in sent(sender):
        light.receive_at(RAW_PORT, packet)
    assert light.leds == shown(frame)[:486] + shown(before)[486:]


@pytest.mark.parametrize("packet_type", ["DRGB", "DNRGB", "DRGBW", "WARLS"])
@pytest.mark.parametrize("timeout", [1, 2, 3, 254])
def test_a_still_picture_stays(packet_type: PacketType, timeout: int) -> None:
    light = Wled(100)
    sender = realtime(100, packet_type, timeout=timeout)
    frame = frame_of(100, "uint8")
    handed_over = 0
    for tenth in range(20 * min(timeout, 20)):
        send_at(sender, frame, tenth / 10)
        packets = sent(sender)[handed_over:]
        handed_over += len(packets)
        for packet in packets:
            light.receive(packet)
        light.wait(0.1)
        assert light.leds == shown(frame)


@pytest.mark.parametrize(
    "packet_type", ["DRGB", "DNRGB", "DRGBW", "WARLS", "adaptive_smallest"]
)
def test_a_light_that_restarts_gets_the_whole_picture(packet_type: PacketType) -> None:
    sender = realtime(100, packet_type)
    frame = frame_of(100, "uint8")
    send_at(sender, frame, 0.0)
    before = len(sent(sender))
    light = Wled(100)
    send_at(sender, frame, 1.5)
    assert len(sent(sender)) > before
    assert show(light, sent(sender)[before:]) == shown(frame)


def test_the_usual_packets_light_1000_leds() -> None:
    light = Wled(1000)
    sender = captured(lambda: UDPRealtimeSender("127.0.0.1", 1000))
    frame = frame_of(1000, "uint8")
    sender.send(frame)
    assert show(light, sent(sender)) == shown(frame)


@pytest.mark.parametrize("packet_type", get_args(PacketType)[:5])
def test_service_keeps_the_light_and_mends_what_got_lost(
    packet_type: PacketType,
) -> None:
    light = Wled(100)
    sender = realtime(100, packet_type)
    frame = frame_of(100, "uint8")
    send_at(sender, frame, 0)
    show(light, sent(sender))
    frame[7] = 1, 2, 3
    send_at(sender, frame, 0.1)
    handed_over = len(sent(sender))  # The light misses the change.
    for tenth in range(2, 100):
        CLOCK.now = tenth / 10
        sender.service()
        for packet in sent(sender)[handed_over:]:
            light.receive(packet)
        handed_over = len(sent(sender))
        light.wait(0.1)
        if tenth > 11:
            assert light.leds == shown(frame)


@pytest.mark.parametrize("timeout", [1, 5, 254])
def test_the_light_goes_back_to_its_own_color_after_the_timeout(timeout: int) -> None:
    light = Wled(3)
    sender = realtime(3, "DRGB", timeout=timeout)
    sender.send(bytes(9))
    show(light, sent(sender))
    light.wait(timeout - 0.02)
    assert light.leds == [DARK] * 3
    light.wait(0.01)
    assert light.leds == [OWN_COLOR] * 3


def test_a_timeout_of_255_never_ends() -> None:
    light = Wled(3)
    sender = realtime(3, "DRGB", timeout=255)
    sender.send(bytes(9))
    show(light, sent(sender))
    light.wait(86400)
    assert light.leds == [DARK] * 3


# E1.31


@pytest.mark.parametrize("dtype", DTYPES)
@pytest.mark.parametrize("pixels", [1, 170, 171, 340, 341, 1000])
def test_e131_lights_every_led(pixels: int, dtype: str) -> None:
    frame = frame_of(pixels, dtype)
    for order in ORDERS:
        light = Wled(pixels, port=SACN_PORT, skip_out_of_sequence=True)
        sender = sacn(pixels, order=order)
        sender.send(frame)
        assert show(light, sent(sender)) == shown(frame, order)
        assert light.mode == MODE_E131
        assert not light.refused


def test_wled_has_no_use_for_the_sync_packet_of_e131() -> None:
    light = Wled(340, port=SACN_PORT)
    sender = sacn(340, sync_universe=63999)
    frame = frame_of(340, "uint8")
    sender.send(frame)
    assert show(light, sent(sender)) == shown(frame)
    assert light.refused == ["E1.31: not a data packet with levels"]


@pytest.mark.parametrize("dtype", DTYPES)
@pytest.mark.parametrize("pixels", [1, 128, 129, 500])
def test_e131_lights_the_white_leds(pixels: int, dtype: str) -> None:
    frame = frame_of(pixels, dtype)
    for order, white in product(ORDERS, WHITES[1:]):
        light = Wled(pixels, port=SACN_PORT, dmx_mode=MULTIPLE_RGBW)
        sender = sacn(pixels, size=512, order=order, white=white)
        sender.send(frame)
        assert show(light, sent(sender)) == shown(frame, order, white)


@pytest.mark.parametrize("address", [1, 4, 100, 508])
@pytest.mark.parametrize("universe", [1, 7, 60000])
def test_e131_starts_where_the_light_does(universe: int, address: int) -> None:
    light = Wled(400, port=SACN_PORT, universe=universe, dmx_address=address)
    sender = sacn(400, universe=universe, start=address)
    sender.send(frame_of(400, "uint8"))
    assert show(light, sent(sender)) == shown(frame_of(400, "uint8"))


def test_no_frame_of_e131_is_out_of_sequence() -> None:
    light = Wled(200, port=SACN_PORT, skip_out_of_sequence=True, priority=100)
    sender = sacn(200)
    for number in range(300):
        frame = frame_of(200, "uint8", number)
        before = len(sent(sender))
        sender.send(frame)
        assert show(light, sent(sender)[before:]) == shown(frame)
    assert not light.refused


def test_a_closed_e131_sender_leaves_the_light_dark() -> None:
    light = Wled(200, port=SACN_PORT)
    sender = sacn(200)
    sender.send(frame_of(200, "uint8"))
    sender.close(blackout=True)
    assert show(light, sent(sender)) == [DARK] * 200


def test_wled_takes_the_highest_priority_of_e131() -> None:
    light = Wled(5, port=SACN_PORT, priority=50)
    high, low, least = (sacn(5, priority=p) for p in (120, 110, 49))
    for number, sender in enumerate((high, low, least)):
        sender.send(frame_of(5, "uint8", number))
    assert show(light, sent(high) + sent(low)) == shown(frame_of(5, "uint8"))
    light.wait(4)
    assert show(light, sent(low)) == shown(frame_of(5, "uint8", 1))
    light.wait(4)
    assert show(light, sent(least)) == [OWN_COLOR] * 5


def test_wled_has_twelve_universes_of_e131() -> None:
    light = Wled(2100, port=SACN_PORT)
    sender = sacn(2100)
    sender.send(frame_of(2100, "uint8"))
    picture = show(light, sent(sender))
    assert picture == shown(frame_of(2040, "uint8")) + [DARK] * 60


def test_wled_refuses_e131_without_levels() -> None:
    light = Wled(5, port=SACN_PORT)
    sender = sacn(5)
    sender.send(frame_of(5, "uint8"))
    packet = sent(sender)[0]
    for at, value in ((21, 8), (43, 1), (117, 3), (125, 0xDD), (112, 0x80), (4, 0)):
        broken = bytearray(packet)
        broken[at] = value
        light.receive(bytes(broken))
    assert len(light.refused) == 6
    assert show(light, [packet[:100]]) == [OWN_COLOR] * 5


# Art-Net


@pytest.mark.parametrize("dtype", DTYPES)
@pytest.mark.parametrize("pixels", [1, 170, 171, 1000])
@pytest.mark.parametrize("sync", [False, True])
def test_art_net_lights_every_led(pixels: int, dtype: str, sync: bool) -> None:
    frame = frame_of(pixels, dtype)
    for order in ORDERS:
        light = Wled(pixels, port=ART_NET_PORT, skip_out_of_sequence=True)
        sender = art_net(pixels, order, sync=sync)
        sender.send(frame)
        assert show(light, sent(sender)) == shown(frame, order)
        assert light.mode == MODE_ART_NET
        assert light.refused == ["Art-Net: opcode 0x5200"] * sync


def test_art_net_and_wled_have_to_begin_with_the_same_universe() -> None:
    """As docs/protocols/artnet.md says: WLED's settings page makes it 0 for Art-Net."""
    frame = frame_of(340, "uint8")
    packets = {}
    for universe in (0, 1):
        sender = art_net(340, universe=universe)
        sender.send(frame)
        packets[universe] = sent(sender)
        light = Wled(340, port=ART_NET_PORT, universe=universe)
        assert show(light, packets[universe]) == shown(frame)

    # The first half is dropped, and the second stands in its place.
    light = Wled(340, port=ART_NET_PORT, universe=1)
    assert show(light, packets[0]) == shown(frame)[170:] + [DARK] * 170
    assert light.refused == ["universe 0 isn't one of its own"]


@pytest.mark.parametrize("pixels", [1, 128, 129, 500])
def test_art_net_lights_the_white_leds(pixels: int) -> None:
    frame = frame_of(pixels, "uint8")
    for order, white in product(ORDERS, WHITES[1:]):
        light = Wled(pixels, port=ART_NET_PORT, dmx_mode=MULTIPLE_RGBW)
        sender = art_net(pixels, order, white, size=512)
        sender.send(frame)
        assert show(light, sent(sender)) == shown(frame, order, white)


@pytest.mark.parametrize("address", [1, 4, 100, 508])
def test_art_net_starts_where_the_light_does(address: int) -> None:
    light = Wled(400, port=ART_NET_PORT, dmx_address=address)
    sender = art_net(400, start=address)
    sender.send(frame_of(400, "uint8"))
    assert show(light, sent(sender)) == shown(frame_of(400, "uint8"))


def test_no_frame_of_art_net_is_out_of_sequence() -> None:
    light = Wled(200, port=ART_NET_PORT, skip_out_of_sequence=True)
    sender = art_net(200)
    for number in range(300):
        frame = frame_of(200, "uint8", number)
        sender.send(frame)
        assert show(light, sent(sender)[-2:]) == shown(frame)
    assert not light.refused


def test_the_first_channel_can_dim_the_light() -> None:
    light = Wled(170, port=ART_NET_PORT, dmx_mode=MULTIPLE_DRGB)
    sender = art_net(170, before=b"\x21", size=512)
    sender.send(frame_of(170, "uint8"))
    assert show(light, sent(sender)) == shown(frame_of(170, "uint8"))
    assert light.brightness == 0x21


@pytest.mark.parametrize("white,level", [("None", 0), ("Brighter", 7)])
@pytest.mark.parametrize("before", [b"", b"\x99"])
def test_one_led_can_color_the_whole_light(
    before: bytes, white: str, level: int
) -> None:
    mode = SINGLE_DRGB if before else SINGLE_RGB
    light = Wled(50, port=ART_NET_PORT, dmx_mode=mode)
    sender = art_net(1, white=white, before=before)
    sender.send(bytes([7, 8, 9]))
    assert show(light, sent(sender)) == [(7, 8, 9, level)] * 50


# The simulator against WLED's own code


def packets_of_all_senders(pixels: int, number: int) -> list[tuple[int, bytes]]:
    """A frame of every protocol, with the port that it goes to."""
    frame: NDArray[np.generic] = frame_of(pixels, "uint8", number * 17)
    made: list[tuple[int, bytes]] = []
    for white in ("None", "Accurate"):
        by_ddp = ddp(pixels, white=white)
        by_art_net = art_net(pixels, white=white, size=512, sync=True)
        by_sacn = sacn(pixels, white=white, priority=90 + number % 20)
        for _ in range(number % 16 + 1):
            by_ddp.send(frame)
        by_art_net.send(frame)
        by_sacn.send(frame)
        made += [(DDP_PORT, p) for p in sent(by_ddp)[-4:]]
        made += [(ART_NET_PORT, p) for p in sent(by_art_net)]
        made += [(SACN_PORT, p) for p in sent(by_sacn)]
    kinds: tuple[PacketType, ...] = get_args(PacketType)
    for kind in kinds:
        by_udp = realtime(pixels, kind, timeout=number % 3 + 1)
        by_udp.send(frame)
        port = RAW_PORT if kind.startswith("RGB") else REALTIME_PORT
        made += [(port, p) for p in sent(by_udp)]
    return made


# Where each header has its flags, sequence number, address, priority and length.
FIELDS = {
    DDP_PORT: (0, 1, 1, 1, 2, 3, 7, 9),
    ART_NET_PORT: (12, 12, 14, 16, 17),
    SACN_PORT: (108, 108, 111, 111, 112, 114, 123, 124),
}


def damaged(port: int, packet: bytes, chance: random.Random) -> bytes:
    """The packet with some of its header changed, cut short, or as it was."""
    what = chance.randrange(10)
    if what == 0:
        return packet[: chance.randrange(len(packet) + 1)]
    if what == 1:
        return packet + chance.randbytes(chance.randrange(1, 9))
    changed = bytearray(packet)
    if what == 2:
        for _ in range(chance.randrange(1, 4)):
            changed[chance.randrange(min(len(changed), 130))] = chance.randrange(256)
    elif what < 8:
        for _ in range(chance.randrange(1, 3)):
            at = chance.choice(FIELDS.get(port, (0, 1, 2, 3))) % len(changed)
            near = changed[at] + chance.randrange(-6, 7)
            value = chance.choice((near, near, chance.randrange(24), 64, 249, 250, 255))
            changed[at] = value % 256
    return bytes(changed)


def line(light: Wled) -> str:
    colors = "".join(f"{w:02x}{r:02x}{g:02x}{b:02x}" for r, g, b, w in light.leds)
    return f"{light.mode} {light.brightness} {colors if light.mode else ''}"


@pytest.fixture(scope="module")
def original(tmp_path_factory: pytest.TempPathFactory) -> Path:
    return build(
        [SHIM / "main.cpp", *sorted(ORIGINAL.glob("*.cpp"))],
        tmp_path_factory.mktemp("wled"),
        include=[SHIM / "include", ORIGINAL],
        options=["-std=c++17", "-DESP32"],
    )


def compare(
    program: Path, settings: tuple[int, ...], commands: bytes, lines: list[str]
) -> None:
    answer = subprocess.run(
        [program, *map(str, settings)],
        input=commands,
        capture_output=True,
        check=True,
        timeout=60,
    )
    for at, (mine, theirs) in enumerate(
        zip(lines, answer.stdout.decode().splitlines(), strict=True)
    ):
        assert mine == theirs, f"command {at}"


@pytest.mark.parametrize("seed", range(12))
def test_the_simulator_does_what_wled_does(original: Path, seed: int) -> None:
    chance = random.Random(seed)
    leds = chance.choice((1, 3, 30, 200, 500))
    dmx_mode = chance.choice(
        (MULTIPLE_RGB, MULTIPLE_RGBW, MULTIPLE_DRGB, SINGLE_RGB, SINGLE_DRGB)
    )
    address, universe = chance.choice((0, 1, 2, 4, 509)), chance.choice((0, 1, 2))
    skip, priority = chance.random() < 0.5, chance.choice((0, 0, 95))
    light = Wled(
        leds,
        dmx_mode=dmx_mode,
        dmx_address=address,
        universe=universe,
        skip_out_of_sequence=skip,
        priority=priority,
    )
    commands = bytearray()
    lines: list[str] = []
    for number in range(24):
        packets = packets_of_all_senders(chance.choice((1, 1, 2, 40, 180)), number)
        chance.shuffle(packets)
        for port, whole in packets:
            packet = damaged(port, whole, chance)
            if packet[:1] == b"\x9c":
                continue  # TPM2.NET, which the simulator leaves out
            commands += b"P" + struct.pack("<HH", port, len(packet)) + packet
            light.receive_at(port, packet)
            lines.append(line(light))
            pause = chance.choice((0, 0, 1, 15, 16, 40, 900, 2600))
            commands += b"W" + struct.pack("<I", pause)
            light.wait(pause / 1000)
            lines.append(line(light))
    settings = (leds, dmx_mode, address, universe, int(skip), priority)
    compare(original, settings, bytes(commands), lines)


@pytest.mark.parametrize("seed", range(10))
def test_the_simulator_reads_adalight_as_wled_does(original: Path, seed: int) -> None:
    chance = random.Random(seed)
    light = Wled(100, port=SERIAL_PORT)
    commands = bytearray()
    lines: list[str] = []
    for number in range(60):
        # Behind a broken header WLED reads the rest as commands. None of these is one.
        frame = frame_of(chance.choice((1, 2, 39, 90, 100, 101)), "uint8", number)
        levels = bytes(level % 64 for level in frame.tobytes())
        data = bytearray(encode_adalight(levels, color_order="RGB"))
        if chance.random() < 0.2:
            size = len(data) - 6
            data[:6] = bytes([0xC9, 0xDA, size >> 8, size % 256])  # TPM2
        if chance.random() < 0.3:
            # Small counts only, or the rest would be one frame.
            data[chance.choice((0, 1, 2, 4, 5))] = chance.choice((1, 65, 97, 100))
        if chance.random() < 0.3:
            data += bytes(chance.choices(b"Adax\0\1\xc9\xff", k=chance.randrange(9)))
        cut = chance.randrange(len(data))
        for piece in (data[:cut], data[cut:]):
            commands += b"S" + struct.pack("<H", len(piece)) + piece
            light.receive(bytes(piece))
            lines.append(line(light))
        pause = chance.choice((0, 0, 0, 20, 2499, 2501))
        commands += b"W" + struct.pack("<I", pause)
        light.wait(pause / 1000)
        lines.append(line(light))
    compare(original, (100, MULTIPLE_RGB, 1, 1, 0, 0), bytes(commands), lines)
