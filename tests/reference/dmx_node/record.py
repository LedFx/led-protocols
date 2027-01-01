"""Records what the original node shows. Needs g++ 14, uuid-dev, and a checkout of
rpidmx512 at the commit that SOURCE.md names:

    python tests/reference/dmx_node/record.py path/to/rpidmx512

The packets are made here, from the tables of the two specifications.
"""

import random
import struct
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).parent
INCLUDES = (
    "common/include include lib-board/include lib-network/include lib-artnet/include"
    " lib-e131/include lib-dmxnode/include lib-display/include lib-configstore/include"
    " lib-dmxmonitor/include lib-rdm/include firmware-template-linux/include"
    " lib-linux/include lib-superloop/include lib-superloop/include/superloop"
    " lib-hwclock/include lib-flash/include lib-dmx/include"
)
BUILDS = {
    "art_net": (
        ["NODE_ARTNET", "ARTNET_VERSION=3"],
        ["lib-artnet/src/node/artnetnode.cpp", "lib-artnet/src/artnetconst.cpp"],
    ),
    "sacn": (
        ["NODE_E131"],
        ["lib-e131/src/node/e131bridge.cpp", "lib-e131/src/e131const.cpp"],
    ),
}


def levels(chance: random.Random) -> bytes:
    """Mostly a few slots, which is enough to tell two pictures apart."""
    return chance.randbytes(chance.choice((0, 1, 2, 3, 12, 30, 30, 30, 512)))


def art_net(chance: random.Random) -> bytes:
    """Art-Net 4, ArtDmx and ArtSync"""
    version = chance.choice((14,) * 30 + (13,))
    if chance.random() < 0.3:
        return b"Art-Net\0" + struct.pack("<H", 0x5200) + bytes([0, version, 0, 0])
    opcode = chance.choice((0x5000,) * 40 + (0x5100, 0x2000))
    data = levels(chance)
    physical = chance.choice((0,) * 12 + (1, 2))
    return (
        b"Art-Net\0"
        + struct.pack("<H", opcode)
        + bytes([0, version, chance.randrange(256), physical])
        + struct.pack("<H", chance.choice((1, 1, 2, 2, 3, 4, 5, 0x101)))
        + struct.pack(">H", len(data) + chance.choice((0,) * 20 + (2, 600)))
        + data
    )


def sacn(chance: random.Random, counts: dict[int, int], source: int) -> bytes:
    """ANSI E1.31-2018, tables 4-1 to 4-3"""
    cid = bytes([source + 10 * (chance.random() < 0.05)]) * 16
    sync = chance.choice((7962,) * 20 + (7963, 0))
    counts[source] = counts.get(source, 0) + chance.choice(
        (1,) * 20 + (0, -1, 30, -19, -20)
    )
    sequence = counts[source] % 256
    if chance.random() < 0.3:
        framing = struct.pack(">HIBHH", 0x700B, 1, sequence, sync, 0)
        root = 8
    else:
        data = levels(chance)
        framing = struct.pack(
            ">HI64sBHBBH",
            0x7000 | (88 + len(data)),
            2,
            b"test",
            chance.choice((100,) * 60 + (99, 99, 101, 120)),
            sync,
            sequence,
            chance.choice((0,) * 20 + (0x20, 0x20, 0x40, 0x80)),
            chance.choice((1, 1, 2, 2, 3, 4, 5)),
        )
        framing += struct.pack(
            ">HBBHHHB", 0x7000 | (11 + len(data)), 2, 0xA1, 0, 1, len(data) + 1, 0
        )
        framing += data
        root = 4
    head = struct.pack(">HH12sH", 16, 0, b"ASC-E1.17", 0x7000 | (22 + len(framing)))
    packet = bytearray(head + struct.pack(">I", root) + cid + framing)
    if root == 4 and chance.random() < 0.04:
        packet[chance.choice((4, 21, 43, 117, 118, 120, 122))] ^= 1
    return bytes(packet)


def commands(protocol: str) -> bytes:
    """Several senders, with pauses long enough for every timeout."""
    chance = random.Random(protocol)
    counts: dict[int, int] = {}
    made = bytearray()
    for number in range(900):
        # For most of the time there is one sender.
        source = chance.choice((1,) * 8 + (2,)) if number % 300 > 150 else 1
        if number % 300 > 270:
            source = chance.choice((1, 2, 3))
        packet = (
            art_net(chance) if protocol == "art_net" else sacn(chance, counts, source)
        )
        made += b"P" + struct.pack("<BH", source, len(packet)) + packet
        if chance.random() < 0.3:
            pause = chance.choice((20,) * 8 + (1500, 2499, 2500, 4000, 9999, 10001))
            made += b"W" + struct.pack("<I", pause)
    return bytes(made)


def record(protocol: str, checkout: Path, program: Path) -> None:
    defines, sources = BUILDS[protocol]
    defines += ["LINUX", "DMXNODE_PORTS=4", "OUTPUT_DMX_MONITOR", "DISABLE_RTC"]
    subprocess.run(
        ["g++", "-std=c++23", "-O1", "-w", "-ffunction-sections", "-Wl,--gc-sections"]
        + [f"-D{name}" for name in defines]
        + [f"-I{checkout / path}" for path in INCLUDES.split()]
        + [str(HERE / "record.cpp"), *(str(checkout / path) for path in sources)]
        + ["-o", str(program)],
        check=True,
    )
    sent, shown = HERE / f"{protocol}.bin", HERE / f"{protocol}.txt"
    sent.write_bytes(commands(protocol))
    subprocess.run([program, sent, shown], check=True)


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as folder:
        for name in BUILDS:
            record(name, Path(sys.argv[1]), Path(folder) / name)
