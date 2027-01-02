"""What is measured: which protocols, how many LEDs, and which senders."""

from dataclasses import dataclass
from typing import Literal, TypeAlias

# make: the packets are made and thrown away. offload and plain: they are sent through the
# card of this name in benchmark/network.py. stream: through a TCP connection on loopback.
Kind: TypeAlias = Literal["make", "offload", "plain", "stream"]
FRAMES_PER_SECOND = 60
# speed: as fast as it goes. calls: one call at 60 frames a second. steady: what arrives of
# 60 frames a second, and what a light shows of it. So are the folders of results called.
Part: TypeAlias = Literal["speed", "calls", "steady"]
PARTS: tuple[Part, ...] = ("speed", "calls", "steady")

OURS = "led-protocols"
# The same sender of sACN, asked for a sync packet after each frame.
OURS_SYNC = "led-protocols with sync"
PLAIN = "plain Python"
# The same two, given a frame of float32, as effects are computed in.
OURS_FLOATS = "led-protocols, float32"
PLAIN_FLOATS = "plain Python, float32"
ALL_OURS = (OURS, OURS_SYNC, OURS_FLOATS)
ALL_PLAIN = (PLAIN, PLAIN_FLOATS)
FLOATS = (OURS_FLOATS, PLAIN_FLOATS)
# Not in any table: plain Python that wastes so many seconds in each call, to see that the
# measuring shows it.
SLOWED = "plain Python, slowed"
SLOWER = 20e-6
# 170 LEDs fill one universe of sACN and Art-Net.
LEDS_PER_UNIVERSE = 170


@dataclass(frozen=True)
class Protocol:
    title: str
    port: int
    leds: tuple[int, ...]
    senders: tuple[str, ...]
    # How many a simulated light has. OSC's server looks each message up among all its
    # addresses, so that playing a recording to more LEDs takes too long.
    light: int = 1_000
    # Larger frames that are also sent at a steady 60 a second.
    large: tuple[int, ...] = (10_000,)
    # How many times the last picture is sent again. led-protocols leaves most of them out
    # and repeats the picture after a second, so this takes longer than a second.
    still: int = 90


PROTOCOLS = {
    "sacn": Protocol(
        "sACN (E1.31)",
        5568,
        (170, 1_000, 10_000, 50_000),
        (OURS, OURS_SYNC, "sacn", "PyArtNet", "QLC+", "OLA", PLAIN, *FLOATS),
    ),
    "artnet": Protocol(
        "Art-Net",
        6454,
        (170, 1_000, 10_000, 50_000),
        (OURS, "stupidArtnet", "PyArtNet", "QLC+", PLAIN, *FLOATS),
    ),
    "ddp": Protocol(
        "DDP",
        4048,
        (170, 1_000, 10_000, 50_000),
        (OURS, "aioddp", PLAIN, *FLOATS),
        large=(10_000, 50_000),
    ),
    "realtime": Protocol(
        "WLED's UDP realtime (DNRGB)",
        21324,
        (170, 1_000, 10_000, 50_000),
        (OURS, PLAIN, *FLOATS),
    ),
    "opc": Protocol(
        "Open Pixel Control",
        7890,
        (170, 1_000, 10_000),
        (OURS, "opc.py", "openpixelcontrol (C)", PLAIN, *FLOATS),
    ),
    "osc": Protocol(
        "OSC, one message for each LED",
        9000,
        (170, 1_000),
        (OURS, "python-osc", "pyliblo3", "oscpy", PLAIN, *FLOATS),
        light=170,
    ),
    "osc-all": Protocol(
        "OSC, one message for all LEDs",
        9000,
        (170, 1_000),
        (OURS, "python-osc", PLAIN, *FLOATS),
        light=170,
    ),
}


@dataclass(frozen=True)
class About:
    """package is what it is called on PyPI. Without one it is built from its source."""

    language: str
    license: str
    url: str
    package: str | None = None
    source: str | None = None


SENDERS = {
    OURS: About("Rust", "MIT OR Apache-2.0", "https://github.com/LedFx/led-protocols"),
    OURS_SYNC: About(
        "Rust", "MIT OR Apache-2.0", "https://github.com/LedFx/led-protocols"
    ),
    OURS_FLOATS: About(
        "Rust", "MIT OR Apache-2.0", "https://github.com/LedFx/led-protocols"
    ),
    PLAIN: About("Python", "MIT OR Apache-2.0", "src/benchmark/plain.py"),
    PLAIN_FLOATS: About("Python", "MIT OR Apache-2.0", "src/benchmark/plain.py"),
    "sacn": About("Python", "MIT", "https://github.com/Hundemeier/sacn", "sacn"),
    "stupidArtnet": About(
        "Python", "MIT", "https://github.com/cpvalente/stupidArtnet", "stupidartnet"
    ),
    "PyArtNet": About(
        "Python",
        "GPL-3.0-or-later",
        "https://github.com/spacemanspiff2007/PyArtNet",
        "pyartnet",
    ),
    "aioddp": About(
        "Python", "Apache-2.0", "https://github.com/amattas/aioddp", "aioddp"
    ),
    "python-osc": About(
        "Python", "Unlicense", "https://github.com/attwad/python-osc", "python-osc"
    ),
    "oscpy": About("Python", "MIT", "https://github.com/kivy/oscpy", "oscpy"),
    "pyliblo3": About(
        "C, from Python",
        "LGPL-2.1-or-later",
        "https://github.com/gesellkammer/pyliblo3",
        "pyliblo3",
    ),
    "opc.py": About(
        "Python",
        "Apache-2.0",
        "https://github.com/zestyping/openpixelcontrol",
        source="openpixelcontrol",
    ),
    "openpixelcontrol (C)": About(
        "C",
        "Apache-2.0",
        "https://github.com/zestyping/openpixelcontrol",
        source="openpixelcontrol",
    ),
    "QLC+": About(
        "C++ with Qt",
        "Apache-2.0",
        "https://github.com/mcallegari/qlcplus",
        source="qlcplus",
    ),
    "OLA": About(
        "C++",
        "LGPL-2.1 and GPL-2.0",
        "https://github.com/OpenLightingProject/ola",
        source="ola",
    ),
}

# These write to a TCP connection. led-protocols sends OPC as one UDP packet.
STREAMS = {"opc.py", "openpixelcontrol (C)"}
# These can't make a packet without sending it: the C client sends the caller's bytes as
# they are, and pyliblo3 gives a message only to its own send().
ONLY_SEND = {"openpixelcontrol (C)", "pyliblo3"}


@dataclass(frozen=True)
class Case:
    protocol: str
    leds: int
    sender: str

    @property
    def name(self) -> str:
        return f"{self.protocol}/{self.leds}/{self.sender}"

    @property
    def kinds(self) -> tuple[Kind, ...]:
        make: tuple[Kind, ...] = () if self.sender in ONLY_SEND else ("make",)
        if self.sender in STREAMS:
            return (*make, "stream")
        return (*make, "offload", "plain")

    @property
    def floats(self) -> bool:
        return self.sender in FLOATS

    @classmethod
    def parse(cls, name: str) -> "Case":
        protocol, leds, sender = name.split("/", 2)
        return cls(protocol, int(leds), sender)


def all_cases() -> list[Case]:
    return [
        Case(name, leds, sender)
        for name, protocol in PROTOCOLS.items()
        for leds in protocol.leds
        for sender in protocol.senders
    ]
