"""Datagrams of one size go to the OS together: a light must not see a difference.

What a sender makes, which the other tests check, is compared with what a socket gets.
"""

import socket
import sys
import threading
from collections.abc import Callable
from pathlib import Path
from typing import NamedTuple
from uuid import UUID

import numpy as np
import pytest
from colors import captured
from network_namespace import run_in_network_namespace
from numpy.typing import NDArray

from led_protocols import (
    ArtNetSender,
    DDPSender,
    E131Sender,
    LifxSender,
    OSCSender,
    TwinklySender,
    UDPRealtimeSender,
)
from led_protocols._sender import Wire
from led_protocols.e131 import ChannelLayout, E131Destinations

Sender = (
    ArtNetSender
    | DDPSender
    | E131Sender
    | LifxSender
    | OSCSender
    | TwinklySender
    | UDPRealtimeSender
)


class Way(NamedTuple):
    """Where a sender sends, and how. "segmented" joins datagrams also on loopback,
    where a user's sender, which is "batched", doesn't."""

    mode: str
    host: str
    port: int
    backend: str = "batched"


def e131(leds: int, way: Way, sync_universe: int | None = None) -> E131Sender:
    return E131Sender._test_sender(
        ChannelLayout(leds * 3),
        E131Destinations.unicast(way.host, way.port),
        source_name="test",
        cid=UUID(int=1),
        sync_universe=sync_universe,
        mode=way.mode,
        backend=way.backend,
    )


def e131_sync(leds: int, way: Way) -> E131Sender:
    return e131(leds, way, 63999)


def art_net(leds: int, way: Way) -> ArtNetSender:
    return ArtNetSender._test_sender(
        destination=way.host,
        port=way.port,
        universe=0,
        packet_size=510,
        even_packet_size=True,
        dmx_start_address=1,
        pixel_count=leds,
        pixels_per_device=0,
        pre_amble=b"",
        post_amble=b"",
        rgb_order="RGB",
        white_mode="None",
        broadcast=False,
        sync=True,
        mode=way.mode,
        backend=way.backend,
    )


def ddp(leds: int, way: Way) -> DDPSender:
    wire = Wire(mode=way.mode, backend=way.backend)
    return captured(lambda: DDPSender(way.host, leds, port=way.port), wire)


def realtime(leds: int, way: Way) -> UDPRealtimeSender:
    return UDPRealtimeSender._test_sender(
        destination=way.host,
        port=way.port,
        pixel_count=leds,
        packet_type="DNRGB",
        timeout=1,
        minimise_traffic=False,
        mode=way.mode,
        backend=way.backend,
    )


def osc(leds: int, way: Way) -> OSCSender:
    """The path, and so the size of a message, grows with the number of its LED."""
    return OSCSender._test_sender(
        destination=way.host,
        port=way.port,
        pixel_count=leds,
        path="/led/{address}",
        send_type="Three_Arguments",
        mode=way.mode,
        backend=way.backend,
    )


def twinkly(leds: int, way: Way) -> TwinklySender:
    return TwinklySender._test_sender(
        destination=way.host,
        port=way.port,
        version=3,
        token=bytes(8),
        pixel_count=leds,
        source_pixels=tuple(range(leds)),
        channel_order=(0, 1, 2),
        mode=way.mode,
    )


def lifx(leds: int, way: Way) -> LifxSender:
    return LifxSender._test_sender(
        destination=way.host,
        port=way.port,
        serial=bytes(6),
        source=2,
        tile_size=None,
        pixel_count=leds,
        source_pixels=tuple(range(leds)),
        mode=way.mode,
    )


# Each sender, and the LEDs in one of its packets.
WITH_A_BACKEND: list[tuple[Callable[[int, Way], Sender], int]] = [
    (e131, 170),
    (e131_sync, 170),
    (art_net, 170),
    (ddp, 480),
    (realtime, 485),
    (osc, 1),
]
SENDERS = [*WITH_A_BACKEND, (twinkly, 300), (lifx, 82)]
# One send takes at most 64 packets, and 45 of the largest.
PACKETS = [1, 2, 3, 46, 64, 65, 130]


def numbered(leds: int) -> NDArray[np.uint8]:
    """A frame whose packets all differ."""
    return (np.arange(leds * 3) * 7 % 251).astype(np.uint8).reshape(-1, 3)


def read(light: socket.socket, datagrams: list[bytes], count: int) -> None:
    light.settimeout(5)
    try:
        # One more than expected, which must not come.
        while len(datagrams) <= count:
            datagrams.append(light.recv(2048))
            light.settimeout(5 if len(datagrams) < count else 0.02)
    except TimeoutError:
        pass


def made_and_received(
    make: Callable[[int, Way], Sender],
    leds_each: int,
    packets: int,
    light: socket.socket,
    backend: str = "batched",
) -> list[tuple[list[bytes], list[bytes]]]:
    """The packets of two frames as a sender makes them and as the light gets them: one
    that fills the last packet, and one that doesn't."""
    host, port = light.getsockname()
    frames = []
    for leds in (packets * leds_each, packets * leds_each - leds_each // 3):
        frame = numbered(leds)
        maker = make(leds, Way("capture", host, port))
        maker.send(frame)
        made = [packet for packet, _ in maker._engine.captures()]
        # It reads while the frame goes out, so that no buffer has to hold all of it.
        received: list[bytes] = []
        reading = threading.Thread(target=read, args=(light, received, len(made)))
        reading.start()
        make(leds, Way("socket", host, port, backend)).send(frame)
        reading.join()
        frames.append((made, received))
    return frames


@pytest.mark.parametrize("packets", PACKETS)
@pytest.mark.parametrize("make,leds_each", WITH_A_BACKEND)
def test_a_socket_gets_the_packets_that_a_sender_makes(
    make: Callable[[int, Way], Sender], leds_each: int, packets: int
) -> None:
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as light:
        light.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, 1 << 20)
        light.bind(("127.0.0.1", 0))
        frames = made_and_received(make, leds_each, packets, light, "segmented")
    for made, received in frames:
        assert len(made) >= packets
        assert received == made


def test_a_frame_takes_few_calls_where_the_os_cuts_it() -> None:
    """65 packets, of which Windows takes 45 in a send, and Linux 64 in a call."""
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as light:
        light.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, 1 << 20)
        light.bind(("127.0.0.1", 0))
        host, port = light.getsockname()
        sender = ddp(65 * 480, Way("socket", host, port, "segmented"))
        sender.send(numbered(65 * 480))
    submissions = 2 if sys.platform in ("linux", "win32") else 65
    assert sender._engine.transport_info()[2] == submissions


# A light in another network namespace, which Linux treats as another computer.
_LIGHT = f"""
import subprocess

def run(command):
    made = subprocess.run(command, shell=True, capture_output=True, text=True)
    if made.returncode:
        print(f"{{command}}: {{made.stderr}}", file=sys.stderr)
        sys.exit(77)

here = os.open("/proc/self/ns/net", os.O_RDONLY)
os.unshare(os.CLONE_NEWNET)
there = os.open("/proc/self/ns/net", os.O_RDONLY)
os.setns(here)
run(f"ip link add v0 type veth peer name v1 netns /proc/{{os.getpid()}}/fd/{{there}}")
run("ip addr add 10.9.0.1/24 dev v0; ip link set v0 up")
os.setns(there)
run("ip addr add 10.9.0.2/24 dev v1; ip link set v1 up")
light = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
light.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, 1 << 20)
light.bind(("10.9.0.2", 0))
light.settimeout(5)
os.setns(here)

sys.path.insert(0, {str(Path(__file__).parent)!r})
"""


@pytest.mark.parametrize("mtu", [1500, 500])
def test_a_light_gets_the_packets_that_a_sender_makes(mtu: int) -> None:
    """Linux refuses to cut a send into datagrams larger than the MTU. They then go out
    one by one, in fragments, as they always did."""
    result = run_in_network_namespace(
        _LIGHT
        + f"""
import test_segmentation as tests

run("ip link set v0 mtu {mtu}")
wrong = []
for make, leds_each in tests.SENDERS:
    for packets in tests.PACKETS:
        for made, received in tests.made_and_received(make, leds_each, packets, light):
            if made != received:
                wrong.append([make.__name__, packets, len(made), len(received)])
print(json.dumps({{"wrong": wrong}}))
"""
    )
    assert result == {"wrong": []}


def test_an_mtu_that_gets_too_small_costs_no_packet() -> None:
    result = run_in_network_namespace(
        _LIGHT
        + """
from led_protocols import DDPSender

sender = DDPSender("10.9.0.2", 480 * 20 + 1, port=light.getsockname()[1])
good, submissions = [], []
for value, mtu in enumerate([1500, 600, 600, 1500]):
    run(f"ip link set v0 mtu {mtu}")
    before = sender._engine.transport_info()[2]
    sender.send(bytes([value]) * (1440 * 20 + 3))
    submissions.append(sender._engine.transport_info()[2] - before)
    packets = [light.recv(2048) for _ in range(21)]
    sizes = [len(packet) for packet in packets if set(packet[10:]) == {value}]
    good.append(sizes == [1450] * 20 + [13])
light.settimeout(0.05)
try:
    extra = len(light.recv(2048))
except TimeoutError:
    extra = 0
print(json.dumps({"good": good, "submissions": submissions, "extra": extra}))
"""
    )
    # Only the first frame after the change is tried both ways.
    assert result == {"good": [True] * 4, "submissions": [1, 2, 1, 1], "extra": 0}


def test_only_another_computer_gets_a_frame_in_one_piece() -> None:
    """A program on this computer could not read that fast: its buffer would overflow."""
    result = run_in_network_namespace(
        _LIGHT
        + """
from led_protocols import DDPSender

run("ip addr add 10.9.0.3/24 dev v0")

def reads(receiver, host):
    # With UDP_GRO a read takes all datagrams that came in one piece.
    receiver.setsockopt(socket.IPPROTO_UDP, 104, 1)
    receiver.settimeout(5)
    sender = DDPSender(host, 480 * 20, port=receiver.getsockname()[1])
    sender.send(bytes(1440 * 20))
    sizes = [len(receiver.recv(65535))]
    while sum(sizes) < 1450 * 20:
        sizes.append(len(receiver.recv(65535)))
    return len(sizes)

counts = {"light": reads(light, "10.9.0.2")}
for host in ("127.0.0.1", "127.0.0.2", "10.9.0.1", "10.9.0.3"):
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as program:
        program.bind((host, 0))
        counts[host] = reads(program, host)
print(json.dumps(counts))
"""
    )
    assert result == {
        "light": 1,
        "127.0.0.1": 20,
        "127.0.0.2": 20,
        "10.9.0.1": 20,
        "10.9.0.3": 20,
    }


def test_a_plain_reader_on_this_computer_keeps_up_with_a_large_frame() -> None:
    """50,000 LEDs are more packets than the default buffer holds. A busy computer may not
    let the reader run in time, so one whole frame of many is enough."""
    result = run_in_network_namespace(
        """
import collections, time
from led_protocols.e131 import ChannelLayout, E131Sender

with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as program:
    program.bind(("127.0.0.1", 0))
    program.settimeout(1)
    layout = ChannelLayout(150_000)
    port = program.getsockname()[1]
    reader = os.fork()
    if reader == 0:
        sequences = collections.Counter()
        try:
            while True:
                sequences[program.recv(2048)[111]] += 1
        except TimeoutError:
            os._exit(0 if 295 in sequences.values() else 1)
    time.sleep(0.1)
    sender = E131Sender.unicast(layout, "127.0.0.1", source_name="test", port=port)
    for _ in range(50):
        sender.send(bytes(150_000))
        time.sleep(0.02)
    print(json.dumps({"whole": os.waitpid(reader, 0)[1] == 0}))
"""
    )
    assert result == {"whole": True}
