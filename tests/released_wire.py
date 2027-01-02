"""What the senders put on the wire, as digests that two versions can compare.

tests/fixtures/released/0.9.1.json comes from the released 0.9.1 wheel, whose package is
still ledfx_senders. To make it again, take this file as it is in v0.12.0, as the senders
are called in another way since then: install the wheel in an environment of its own,
change the two imports to that name, and run the file with that environment's Python.

20 of its digests are not from 0.9.1: "realtime 200 WARLS" and "realtime 200
adaptive_smallest". The third frame there changes a few LEDs after the keepalive interval
is over. 0.9.1 sends only these LEDs, and the senders now send every LED.

The announcements of E1.31 name the sync universe now, which 0.9.1 left out. Here it is
taken out of them again, so that all other bytes can be compared.

"ddp 1444 channels" has nothing to compare any more: DDPSender sends whole LEDs.

Those senders get every setting, so that a default which changes goes unseen. tests/fixtures/
released/0.12.0.json is for the defaults: it has the calls of 0.12.0 with as few settings as
it took, and what came to a socket at HOST for each of the FRAMES. defaults() makes the same
senders with as few settings as they take now.
"""

import hashlib
import json
from collections.abc import Callable, Iterator
from functools import partial
from itertools import product
from typing import get_args
from uuid import UUID

import numpy as np
from colors import WHITE_MODES, Clock, captured, send_at, sent, service_at
from numpy.typing import NDArray

from led_protocols import (
    ArtNetSender,
    DDPSender,
    E131Sender,
    LifxSender,
    NanoleafSender,
    OPCSender,
    OSCSender,
    Sender,
    SharedE131Sender,
    TwinklySender,
    UDPRealtimeSender,
)
from led_protocols._sender import ColorOrder, Wire, _on_wire
from led_protocols.udp_realtime import PacketType

RECEIVER = "192.0.2.10"
DTYPES = ("uint8", "float32", "float64", "int16", "float16")
ART_NET_SEQUENCE = 12
SYNC_UNIVERSE = 63999


def frames(pixels: int, dtype: str) -> list[NDArray[np.generic]]:
    """Three frames: all levels, the same again, and one with a few LEDs changed."""
    levels = np.arange(pixels * 3) * 37 % 256
    if dtype.startswith("float"):
        levels = levels * 0.997 + 0.3
    first = levels.reshape(pixels, 3).astype(dtype)
    third = first.copy()
    third[:: max(1, pixels // 3)] = 7
    return [first, first, third]


def digest(packets: list[tuple[bytes, str]], *, numbered: bool = True) -> str:
    """One digest of every packet and its address; numbered=False leaves out Art-Net's
    sequence numbers."""
    result = hashlib.sha256()
    for packet, destination in packets:
        if not numbered:
            packet = packet[:ART_NET_SEQUENCE] + b"\0" + packet[ART_NET_SEQUENCE + 1 :]
        result.update(f"{destination} {len(packet)} ".encode() + packet)
    return result.hexdigest()


def dark_once(packets: list[tuple[bytes, str]], start: int) -> list[tuple[bytes, str]]:
    """The dark picture goes out three times since 0.13.0. Leave out the second and the
    third of those from `start` on, also in the numbers of what follows."""
    closing = packets[start:]
    ends = [(p, d) for p, d in closing if len(p) == 638 and p[112] & 0x40]
    size, rest = divmod(len(closing) - len(ends), 3)
    assert size and not rest
    return [
        *packets[: start + size],
        *((p[:111] + bytes([(p[111] - 2) % 256]) + p[112:], d) for p, d in ends),
    ]


def art_net() -> Iterator[tuple[str, str]]:
    layouts = [
        # pixels, universe, packet size, even, first channel, LEDs each, before, after
        (1, 0, 510, True, 1, 0, b"", b""),
        (170, 3, 510, True, 1, 0, b"", b""),
        (171, 254, 512, True, 1, 0, b"", b""),
        (1000, 32000, 510, True, 9, 0, b"\xff\x80", b"\x40"),
        (13, 1, 1, True, 1, 0, b"", b""),
        (13, 1, 1, False, 1, 0, b"", b""),
        (400, 7, 511, True, 512, 7, b"\xff\x80", b"\x40"),
        (400, 7, 511, False, 512, 7, b"", b"\x40"),
        (60, 2, 512, True, 100, 1, b"\x01\x02\x03\x04\x05\x06\x07", b"\x08\x09"),
    ]
    colors: list[tuple[ColorOrder, str]] = [
        ("RGB", "None"),
        ("GRB", "None"),
        ("RGB", "Zero"),
        ("BGR", "Brighter"),
        ("BRG", "Accurate"),
    ]
    for (number, layout), (order, white), dtype in product(
        enumerate(layouts), colors, DTYPES
    ):
        pixels, universe, size, even, start, group, before, after = layout
        sender = captured(
            partial(
                ArtNetSender,
                RECEIVER,
                pixels,
                universe=universe,
                universe_size=size,
                even_packet_size=even,
                start_channel=start,
                pixels_per_device=group,
                pre_amble=before,
                post_amble=after,
                color_order=order,
                white_mode=WHITE_MODES[white],
            )
        )
        for frame in frames(pixels, dtype):
            sender.send(frame)
        start = len(sender._engine.captures())
        sender.close(blackout=True)
        packets = dark_once(sender._engine.captures(), start)
        yield (
            f"art-net layout {number} {order} {white} {dtype}",
            digest(packets, numbered=False),
        )


def ddp() -> Iterator[tuple[str, str]]:
    for pixels, identifier, dtype in product((1, 480, 481, 1500), (1, 249), DTYPES):
        with _on_wire(Wire(mode="capture")):
            sender = DDPSender(RECEIVER, pixels, destination_id=identifier)
        for frame in frames(pixels, dtype):
            sender.send(frame)
        yield (
            f"ddp {pixels} to {identifier} {dtype}",
            digest(sender._engine.captures()),
        )


def udp_realtime() -> Iterator[tuple[str, str]]:
    kinds: tuple[PacketType, ...] = get_args(PacketType)
    for pixels, packet_type, skip_unchanged, dtype in product(
        (1, 200, 364, 365, 1000),
        kinds,
        (True, False),
        DTYPES,
    ):
        if packet_type == "RGB (HyperHDR)" and pixels > 500:
            continue  # 0.9.1 sent DNRGB instead, which HyperHDR drops
        clock = Clock()
        with _on_wire(Wire(mode="capture", clock=clock)):
            sender = UDPRealtimeSender(
                RECEIVER,
                pixels,
                packet_type=packet_type,
                skip_unchanged=skip_unchanged,
                keepalive_interval=1.0,
            )
        for number, frame in enumerate([*frames(pixels, dtype), bytes(pixels * 3)]):
            clock.now = number * 0.7
            sender.send(frame)
        yield (
            f"realtime {pixels} {packet_type} minimise={skip_unchanged} {dtype}",
            digest(sender._engine.captures()),
        )


def announced_as_then(packet: bytes) -> bytes:
    """A packet of E1.31, without the sync universe in the list of an announcement."""
    if packet[18:22] != bytes([0, 0, 0, 8]) or packet[40:44] != bytes([0, 0, 0, 2]):
        return packet
    assert packet[-2:] == SYNC_UNIVERSE.to_bytes(2, "big")
    shorter = bytearray(packet[:-2])
    for length in (16, 38, 112):  # of the three layers, each with the flags 0x7
        shorter[length + 1] -= 2
    return bytes(shorter)


def e131() -> Iterator[tuple[str, str]]:
    ways: dict[str, Callable[..., E131Sender]] = {
        "unicast": partial(E131Sender, RECEIVER),
        "broadcast": partial(E131Sender, "192.0.2.255", port=6000, broadcast=True),
        "multicast": E131Sender.multicast,
    }
    layouts = [
        # pixels, universe, universe size, channels to skip
        (1, 1, 510, 0),
        (171, 63000, 510, 0),
        (171, 5, 512, 7),
        (20, 9, 1, 2),
        (300, 2, 100, 250),
    ]
    for (name, make), layout, dtype in product(ways.items(), layouts, DTYPES):
        pixels, universe, size, offset = layout
        sender = captured(
            partial(
                make,
                pixels,
                universe=universe,
                universe_size=size,
                start_channel=offset + 1,
                source_name="LedFx",
                sync_universe=SYNC_UNIVERSE,
                priority=101,
                cid=UUID(int=0x1234),
            )
        )
        for frame in frames(pixels, dtype):
            send_at(sender, frame, 0.0)
        service_at(sender, 0.5)
        service_at(sender, 1.5)
        start = len(sender._engine.captures())
        sender.close(blackout=True)
        captures = dark_once(sender._engine.captures(), start)
        packets = [(announced_as_then(p), d) for p, d in captures]
        yield f"e1.31 {name} {layout} {dtype}", digest(packets)
    # Channels need not be whole LEDs.
    source = captured(
        lambda: SharedE131Sender(
            RECEIVER,
            source_name="LedFx",
            sync_universe=SYNC_UNIVERSE,
            cid=UUID(int=0x1234),
        )
    )
    levels = bytes(range(256)) * 2 + b"\x01\x02"
    source.add_universe(1, 510).fill(levels[:510])
    source.add_universe(2, 4).fill(levels[510:])
    source.send()
    source.close()
    yield "e1.31 514 channels", digest(source._engine.captures())


HOST = "127.0.0.1"
# Colors that LifxSender rounds as 0.12.0 did.
FIRST = bytes([255, 0, 0, 0, 255, 0, 255, 255, 255])
LAST = bytes([0, 0, 0, 255, 255, 255, 255, 0, 255])
# The second of each, and the frame.
FRAMES = [(0, FIRST), (2, FIRST), (6, FIRST), (7, LAST)]

DEFAULTS: dict[str, Callable[..., Sender]] = {
    "Art-Net": partial(ArtNetSender, HOST, 3),
    "DDP": partial(DDPSender, HOST, 3),
    "E1.31": partial(E131Sender, HOST, 3, source_name="LedFx", cid=UUID(int=1)),
    "LIFX": partial(LifxSender, HOST, 3, serial=bytes(6), source=2),
    "Nanoleaf": partial(NanoleafSender, HOST, (1, 2, 3)),
    "OPC": partial(OPCSender, HOST, 3),
    "OSC": partial(OSCSender, HOST, 3),
    "Twinkly": partial(TwinklySender, HOST, 3, token=bytes(8)),
    "UDP realtime": partial(UDPRealtimeSender, HOST, 3),
    "HyperHDR": partial(
        UDPRealtimeSender, HOST, 3, packet_type="RGB (HyperHDR)", timeout=10
    ),
}


def packets(make: Callable[[], Sender]) -> list[list[str]]:
    """What goes out for each of the FRAMES, as hexadecimal digits."""
    clock = Clock()
    with _on_wire(Wire(mode="capture", clock=clock)):
        sender = make()
    done = 0
    result = []
    for now, frame in FRAMES:
        # The light of that socket answered nothing, which LifxSender waits for.
        clock.now = 0 if isinstance(sender, LifxSender) else now
        sender.send(frame)
        captures = sent(sender)
        result.append([packet.hex() for packet in captures[done:]])
        done = len(captures)
    return result


def digests() -> dict[str, str]:
    return dict([*art_net(), *ddp(), *udp_realtime(), *e131()])


if __name__ == "__main__":
    print(json.dumps(digests(), indent=1))
