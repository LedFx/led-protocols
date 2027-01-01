"""Makes recording.json again, from the firmware itself. SOURCE.md says more.

    python tests/reference/hyperserial/record.py FOLDER

It needs git, a C++17 compiler and the network. FOLDER gets the sources and programs.
"""

import hashlib
import json
import random
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
SHIM = HERE / "shim"

SOURCES = {
    "ESP32": ("awawa-dev/HyperSerialESP32", "4e851a8e07e0c3639ade12d8c2b0ad3020e1fe47"),
    "ESP8266": (
        "awawa-dev/HyperSerialEsp8266",
        "9a3cec79856a396f1900a941349f249a00db238f",
    ),
    "Pico": ("awawa-dev/HyperSerialPico", "d71669a58c77cd2efa21fe110ff9491667e7d28c"),
    # Each ESP firmware's LED driver, as its platformio.ini names it.
    "ESP32 strips": (
        "awawa-dev/NeoPixelBus",
        "cb98c52c8da6ad18c300c2a0e5862946d19265b9",
    ),
    "ESP8266 strips": (
        "Makuna/NeoPixelBus",
        "f90beb6fc2c1688b95b5352b6b5f9bf17a3c7845",
    ),
}
# The flags of platformio.ini and CMakeLists.txt.
STRIPS = {
    "SK6812 cold": ["-DNEOPIXEL_RGBW", "-DCOLD_WHITE"],
    "SK6812 neutral": ["-DNEOPIXEL_RGBW"],
    "WS281x": ["-DNEOPIXEL_RGB"],
    "APA102": ["-DSPILED_APA102"],
    "WS2801": ["-DSPILED_WS2801"],
}
PINS = ["-DDATA_PIN=3", "-DCLOCK_PIN=2", "-DSPI_INTERFACE=spi0"]
SDK_HEADERS = """
FreeRTOS.h task.h semphr.h tusb.h tusb_config.h neopixel.pio.h neopixel_ws2812b.pio.h
hardware/clocks.h hardware/dma.h hardware/irq.h hardware/spi.h pico/binary_info.h
pico/multicore.h pico/sem.h pico/stdio.h pico/stdio/driver.h pico/stdlib.h
"""
# What the tests compile: the ESP32's firmware, under the MIT license.
COPIED = ("LICENSE", "src/main.cpp") + tuple(
    f"include/{name}.h"
    for name in ("main", "framestate", "base", "calibration", "statistics")
)


def fetch(name: str, folder: Path) -> Path:
    repository, commit = SOURCES[name]
    target = folder / name.replace(" ", "-")
    if not target.exists():
        subprocess.run(["git", "init", "-q", str(target)], check=True)
        url = f"https://github.com/{repository}"
        git = ["git", "-C", str(target)]
        subprocess.run([*git, "fetch", "-q", "--depth=1", url, commit], check=True)
        subprocess.run([*git, "checkout", "-q", "FETCH_HEAD"], check=True)
    return target


def copy_original(source: Path) -> None:
    """Only the blanks at the ends of lines and of files differ from the source."""
    for name in COPIED:
        lines = (source / name).read_text(encoding="utf-8").rstrip().splitlines()
        text = "\n".join(line.rstrip() for line in lines) + "\n"
        target = HERE / "original" / Path(name).name
        target.write_text(text, encoding="utf-8", newline="\n")


def build(board: str, strip: str, folder: Path) -> Path:
    source = fetch(board, folder)
    if board == "Pico":
        sdk = folder / "pico-sdk"
        for name in SDK_HEADERS.split():
            (sdk / name).parent.mkdir(parents=True, exist_ok=True)
            (sdk / name).write_text(f'#include "{SHIM}/pico.h"\n')
        main = source / "source" / "main.cpp"
        flags = ["-DPICO", f"-I{sdk}"]
    else:
        main = source / "src" / "main.cpp"
        strips = fetch(f"{board} strips", folder)
        flags = ["-DSERIALCOM_SPEED=2000000", f"-I{SHIM}", f"-I{strips}/src"]
    program = folder / f"{board}-{strip}".replace(" ", "-")
    compiled = subprocess.run(
        ["g++", "-std=c++17", "-w", "-O1", f'-DFIRMWARE="{main}"']
        + [*flags, f"-I{source}/include", *STRIPS[strip], *PINS]
        + [str(SHIM / "main.cpp"), "-o", str(program)],
        capture_output=True,
        text=True,
        check=False,
    )
    if compiled.returncode:
        sys.exit(compiled.stderr)
    return program


def frame(levels: bytes, kind: str = "wa", calibration: bytes = b"") -> bytes:
    """As HyperHDR sends it: CreateHeader, writeFiniteColors and writeInfiniteColors in

    https://github.com/awawa-dev/HyperHDR/blob/56912d746cebd3c7fa78186991574758554cce7c/sources/led-drivers/serial/DriverSerialAdalight.cpp
    """
    count = len(levels) // (4 if kind[0] == "W" else 3)
    high, low = (count - 1).to_bytes(2, "big")
    header = b"A" + kind.encode() + bytes([high, low, high ^ low ^ 0x55])
    data = levels + calibration
    return header + data + check_bytes(data)


def check_bytes(data: bytes) -> bytes:
    fletcher1 = fletcher2 = fletcher_ext = position = 0
    for byte in data:
        fletcher_ext = (fletcher_ext + (byte ^ position)) % 255
        position = (position + 1) % 256
        fletcher1 = (fletcher1 + byte) % 255
        fletcher2 = (fletcher2 + fletcher1) % 255
    return bytes([fletcher1, fletcher2, 0xAA if fletcher_ext == 0x41 else fletcher_ext])


def streams() -> dict[str, list[bytes]]:
    """Pieces of a serial stream, by what is in them."""
    chance = random.Random(2027)
    one, two = frame(chance.randbytes(15)), frame(chance.randbytes(15))
    white = frame(chance.randbytes(20), "Wa")
    calibrated = frame(chance.randbytes(15), "wA", bytes([200, 100, 50, 25]))
    avoided = next(
        levels
        for levels in iter(lambda: chance.randbytes(15), b"")
        if sum(byte ^ at for at, byte in enumerate(levels)) % 255 == 0x41
    )
    made = {
        "one LED": [frame(bytes([1, 2, 3]))],
        "other counts": [one, frame(chance.randbytes(6)), frame(chance.randbytes(300))],
        "all levels": [frame(bytes(range(256)) * 3)],
        "calibration": [one, calibrated, calibrated, one, one],
        "four channels": [white, one, white],
        "low brightness": [frame(bytes([9, 8, 7, 0, 6, 5, 4, 30, 3, 2, 1, 31]), "Wa")],
        "four channels with a calibration": [frame(chance.randbytes(24), "WA"), one],
        "third check byte of an A": [frame(avoided), one],
        "third check byte as it is": [frame(avoided)[:-1] + b"A", one, two],
        "Adalight": [b"Ada" + one[3:-3], two],
        "an A too many": [b"A" + one, two],
        "nothing but noise before it": [b"\0\xffwaW" + one],
        "cut short": [one[:-7], two, one, two],
        "hello": [bytes.fromhex("4177412aa215") + b"hyperhdr", one],
        "goodbye": [one, bytes.fromhex("4177412aa235") + b"hyperhdr", two],
        "byte by byte": [bytes([byte]) for byte in frame(bytes(range(6)))],
        "4096 LEDs": [frame(bytes(at * 7 % 251 for at in range(4096 * 3))), one],
        "4097 LEDs": [frame(bytes(4097 * 3))[:40], one],
        "65536 LEDs": [frame(bytes(65536 * 3))[:40], one],
        "0 as 255 in the first byte": [frame(bytes(6))[:6] + b"\xff" + bytes(5)],
        "0 as 255 in the second byte": [frame(bytes(6))[:6] + b"\0\xff" + bytes(4)],
    }
    for name in ("0 as 255 in the first byte", "0 as 255 in the second byte"):
        made[name].append(check_bytes(bytes(6)))
    for at in range(len(one)):
        broken = bytearray(one)
        broken[at] ^= 1 << chance.randrange(8)
        made[f"byte {at} broken"] = [bytes(broken), two, one]
    return made


def record(program: Path, pieces: list[bytes]) -> list[list[int | str]]:
    """After each piece: frames shown, hellos said, and what the LEDs were sent."""
    lines = "".join(piece.hex() + "\n" for piece in pieces)
    answer = subprocess.run(
        [str(program)], input=lines, capture_output=True, text=True, check=True
    )
    result: list[list[int | str]] = []
    for line in answer.stdout.splitlines():
        frames, hellos, wire = line.split(" ")
        if program.name == "Pico-APA102":
            wire = wire[8:-8]  # the start and the end of the strip's own frame
        if len(wire) > 1000:
            wire = "sha256 " + hashlib.sha256(bytes.fromhex(wire)).hexdigest()
        result.append([int(frames), int(hellos), wire])
    return result


def main() -> None:
    folder = Path(sys.argv[1]).resolve()
    folder.mkdir(parents=True, exist_ok=True)
    (HERE / "original").mkdir(exist_ok=True)
    copy_original(fetch("ESP32", folder))
    made = streams()
    shown = {}
    for board in ("ESP32", "ESP8266", "Pico"):
        for strip in STRIPS:
            program = build(board, strip, folder)
            shown[f"{board}, {strip}"] = {
                name: record(program, pieces) for name, pieces in made.items()
            }
    sent = {name: [piece.hex() for piece in pieces] for name, pieces in made.items()}
    text = json.dumps({"sent": sent, "shown": shown}, separators=(",", ":"))
    for name in ('"shown":', *(f'"{firmware}":' for firmware in shown)):
        text = text.replace(name, "\n" + name)
    (HERE / "recording.json").write_text(text + "\n", encoding="utf-8", newline="\n")


if __name__ == "__main__":
    main()
