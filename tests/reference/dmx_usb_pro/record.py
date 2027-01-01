"""Record what OLA and QLC+ say to a simulated box, and what they make of its answers.

    PYTHONPATH=tests python -m reference.dmx_usb_pro.record OLA QLCPLUS QT BUILD

OLA and QLCPLUS are checkouts at the commits below, QT is a folder of Qt 6 for the
compiler (such as 6.8.3/gcc_64), and BUILD an empty folder. It compiles their own code
for these boxes with record_ola.cpp and record_qlcplus.cpp and writes recorded.json. It
needs Linux and g++.
"""

import json
import socket
import subprocess
import sys
from collections.abc import Callable, Iterator
from dataclasses import asdict, dataclass
from pathlib import Path

from reference.dmx_usb_pro.simulator import DmxUsbPro, Fixture, Identity

HERE = Path(__file__).parent
RECORDED = HERE / "recorded.json"
OLA = "3f870a79b69e08a8553df360c82635113c192504"
QLCPLUS = "20e54a5145d404cf7f98718255ba75ab2b681367"
SERIAL_NUMBER = bytes.fromhex("67452301")


def enttec() -> DmxUsbPro:
    """Enttec's box, with a bar of 8 LEDs on its line."""
    return DmxUsbPro(Fixture(1, "RGB" * 8), serial_number=SERIAL_NUMBER)


def ultradmx_pro() -> DmxUsbPro:
    """DMXking's box with two universes, and a bar of 8 LEDs on each line."""
    return DmxUsbPro(
        Fixture(1, "RGB" * 8),
        second_port=(Fixture(1, "RGB" * 8),),
        serial_number=SERIAL_NUMBER,
        manufacturer=Identity(0x6A6B, b"DMXking.com"),
        device=Identity(2, b"ultraDMX Pro"),
    )


BOXES: dict[str, Callable[[], DmxUsbPro]] = {
    "enttec": enttec,
    "ultradmx_pro": ultradmx_pro,
}


@dataclass(frozen=True)
class Recording:
    """A run of one program against one box."""

    program: str
    action: list[str]
    box: str
    # Each message of the program and what the box wrote after it, in hex.
    exchange: list[tuple[str, str]]
    # What the program printed: what it made of the answers.
    found: dict[str, str]


RUNS = [
    ("ola", "enttec", "detect"),
    ("ola", "ultradmx_pro", "detect"),
    ("ola", "enttec", "parameters"),
    ("ola", "enttec", "parameters 10 2 30"),
    *(("ola", "enttec", f"frame {n} 5") for n in (3, 24, 25, 512)),
    ("ola", "ultradmx_pro", "two_frames 512 5"),
    ("qlcplus", "enttec", "detect"),
    ("qlcplus", "ultradmx_pro", "detect"),
    ("qlcplus", "enttec", "frame 512 5"),
    ("qlcplus", "ultradmx_pro", "two_frames 512 5"),
    ("qlcplus", "enttec", "eurolite 512 5"),
]


def recordings() -> list[Recording]:
    """What recorded.json has."""
    return [
        Recording(**run | {"exchange": [(a, b) for a, b in run["exchange"]]})
        for run in json.loads(RECORDED.read_text(encoding="utf-8"))
    ]


def messages(stream: bytearray) -> Iterator[bytes]:
    """Take the whole messages from the front of what arrived."""
    while len(stream) >= 4:
        length = int.from_bytes(stream[2:4], "little") + 5
        if len(stream) < length:
            return
        yield bytes(stream[:length])
        del stream[:length]


def record(binary: Path, program: str, name: str, action: str) -> Recording:
    box = BOXES[name]()
    ours, theirs = socket.socketpair()
    exchange: list[tuple[str, str]] = []
    with (
        ours,
        subprocess.Popen(
            [binary, str(theirs.fileno()), *action.split()],
            pass_fds=[theirs.fileno()],
            stdout=subprocess.PIPE,
            text=True,
        ) as process,
    ):
        theirs.close()
        stream = bytearray()
        while data := ours.recv(4096):
            stream += data
            for message in messages(stream):
                box.receive(message)
                answer = box.answers()
                # QLC+ sends its last picture again and again.
                if (pair := (message.hex(), answer.hex())) not in exchange:
                    exchange.append(pair)
                if answer:
                    ours.sendall(answer)
        printed, _ = process.communicate(timeout=10)
    if process.returncode or stream:
        raise RuntimeError(f"{program} {action}: {process.returncode}, {stream.hex()}")
    found = dict(line.split(" ", 1) for line in printed.splitlines())
    return Recording(program, action.split(), name, exchange, found)


def check_commit(folder: Path, commit: str) -> None:
    head = subprocess.check_output(
        ["git", "-C", folder, "rev-parse", "HEAD"], text=True
    )
    if head.strip() != commit:
        raise SystemExit(f"{folder} is not at {commit}")


def compile_ola(ola: Path, binary: Path) -> None:
    check_commit(ola, OLA)
    sources = [
        *(
            ola / "plugins/usbpro" / f"{name}.cpp"
            for name in (
                "BaseUsbProWidget",
                "GenericUsbProWidget",
                "UltraDMXProWidget",
                "UsbProWidgetDetector",
            )
        ),
        ola / "common/io/Descriptor.cpp",
        ola / "common/utils/DmxBuffer.cpp",
        ola / "common/utils/StringUtils.cpp",
        ola / "common/strings/Format.cpp",
        ola / "common/strings/Utils.cpp",
    ]
    include = [f"-I{ola / 'include'}", f"-I{ola}"]
    subprocess.check_call(
        ["g++", "-std=gnu++98", "-w", *include, "-o", binary]
        + [HERE / "record_ola.cpp", *sources]
    )


def compile_qlcplus(qlcplus: Path, qt: Path, binary: Path) -> None:
    check_commit(qlcplus, QLCPLUS)
    plugin = qlcplus / "plugins/dmxusb/src"
    interfaces = qlcplus / "plugins/interfaces"
    midi = qlcplus / "plugins/midi/src/common"
    with_signals = (
        *(
            plugin / f"{name}.h"
            for name in (
                "enttecdmxusbpro",
                "enttecdmxusbopen",
                "dmxusbopenrx",
                "vinceusbdmx512",
                "usbdmxlegacy",
            )
        ),
        interfaces / "qlcioplugin.h",
    )
    sources = [
        *(header.with_suffix(".cpp") for header in with_signals),
        *(
            plugin / f"{name}.cpp"
            for name in (
                "dmxinterface",
                "dmxusbwidget",
                "euroliteusbdmxpro",
                "nanodmx",
                "stageprofi",
            )
        ),
        midi / "midiprotocol.cpp",
    ]
    for header in with_signals:
        generated = binary.parent / f"moc_{header.stem}.cpp"
        subprocess.check_call(
            [qt / "libexec/moc", f"-I{interfaces}", header, "-o", generated]
        )
        sources.append(generated)
    folders = (plugin, interfaces, midi, qt / "include", qt / "include/QtCore")
    subprocess.check_call(
        ["g++", "-std=c++17", "-w", "-fPIC", "-DDMXUSB_SERIAL_IFACE"]
        + ["-include", "dmxinterface.h", *(f"-I{folder}" for folder in folders)]
        + ["-o", binary, HERE / "record_qlcplus.cpp", *sources]
        + [f"-L{qt / 'lib'}", f"-Wl,-rpath,{qt / 'lib'}", "-lQt6Core"]
    )


def main() -> None:
    ola, qlcplus, qt, build = (Path(path).resolve() for path in sys.argv[1:])
    binaries = {name: build / f"{name}_box" for name in ("ola", "qlcplus")}
    compile_ola(ola, binaries["ola"])
    compile_qlcplus(qlcplus, qt, binaries["qlcplus"])
    runs = [
        asdict(record(binaries[program], program, box, action))
        for program, box, action in RUNS
    ]
    RECORDED.write_text(json.dumps(runs, indent=1) + "\n")


if __name__ == "__main__":
    main()
