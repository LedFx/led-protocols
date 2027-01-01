"""Run the maker's own client against the simulated lamp, and write recording.json.

    python tests/reference/yeelight/recorder/record.py

Needs git, a C++ compiler (c++ or $CXX) and github.com. No lamp, and no network besides.
"""

import json
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).parent
sys.path.insert(0, str(HERE.parents[2]))

from reference.yeelight.simulator import YeelightLamp

REPOSITORY = "https://github.com/Yeelight/Yeelight-Chroma-Connector"
COMMIT = "769a616b9012877baf7fa3df426b38ca6697a167"
SOURCES = "ChromaBroadcastSampleApplication"
DIALOG = f"{SOURCES}/ChromaBroadcastSampleApplicationDlg.cpp"
FUNCTIONS = (
    "unsigned char CalculateBrightByRGB",
    "bool CChromaBroadcastSampleApplicationDlg::IsSupportUDP",
    "void CChromaBroadcastSampleApplicationDlg::SendBrightneesToLight",
)
SESSION = "chroma udp_sess_new udp_sess_keep_alive"
LAMPS = {
    "a bulb": f"set_power set_bright set_rgb set_scene {SESSION}",
    "a back light": f"set_power set_scene bg_set_power bg_set_bright bg_set_rgb {SESSION}",
    "a back light with scenes": "set_power set_scene bg_set_power bg_set_bright"
    f" bg_set_rgb bg_set_scene {SESSION}",
}
COLORS = (0xFF0000, 0x00FF00, 0x0000FF, 0x123456, 0xFFFFFF, 0x010000)


def build(folder: Path) -> Path:
    """The maker's client, with stand-ins for the parts of Windows that it uses."""
    source = folder / "source"
    subprocess.run(["git", "init", "-q", source], check=True)
    fetch = ["fetch", "-q", "--depth", "1", REPOSITORY, COMMIT]
    subprocess.run(["git", "-C", source, *fetch], check=True)
    subprocess.run(["git", "-C", source, "checkout", "-q", COMMIT], check=True)
    dialog = (source / DIALOG).read_text(encoding="utf-8").replace("\r\n", "\n")
    functions = []
    for name in FUNCTIONS:
        found = re.search(
            rf"^{re.escape(name)}\(.*?^}}$", dialog, re.DOTALL | re.MULTILINE
        )
        assert found, name
        functions.append(found[0])
    (folder / "dialog_functions.inc").write_text("\n\n".join(functions))
    program = folder / "client"
    compiler = os.environ.get("CXX", "c++")
    # HERE first: its stdafx.h stands in for the maker's, which needs Windows.
    (folder / "CUdpLight.cpp").write_bytes(
        (source / SOURCES / "CUdpLight.cpp").read_bytes()
    )
    (folder / "CUdpLight.h").write_bytes(
        (source / SOURCES / "CUdpLight.h").read_bytes()
    )
    files = [HERE / "main.cpp", folder / "CUdpLight.cpp"]
    subprocess.run(
        [compiler, "-w", "-I", HERE, "-I", folder, *files, "-o", program], check=True
    )
    return program


class Client:
    def __init__(self, program: Path) -> None:
        self._process = subprocess.Popen(
            [program],
            stdin=subprocess.PIPE,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.PIPE,
            text=True,
        )

    def do(self, command: str) -> dict[str, object]:
        assert self._process.stdin and self._process.stderr
        self._process.stdin.write(command + "\n")
        self._process.stdin.flush()
        step: dict[str, object] = {"do": command}
        while line := self._process.stderr.readline().split():
            if line[0] == "sent":
                assert line[2] == "55444"
                step["sent"] = bytes.fromhex(line[3]).decode()
            else:
                step["value"], step["type"] = int(line[1]), int(line[2])
                if command.startswith("answer"):
                    step["token"] = line[4]
                return step
        raise RuntimeError("the client ended")

    def close(self) -> None:
        self._process.communicate()


def record_lamp(program: Path, support: str) -> list[dict[str, object]]:
    client = Client(program)
    seconds = iter(range(10_000))
    lamp = YeelightLamp(support, now=lambda: float(next(seconds)))
    steps = []
    commands = ["support " + support, "open", "alive"]
    for color in COLORS:
        commands += [f"scene {color} {1 + color % 100} sudden 0", "alive"]
    commands += ["bright 37", "off sudden 0", "off sudden 0"]
    commands += [f"scene {COLORS[3]} 50 smooth 500"] * 2 + ["off smooth 30", "alive"]
    for command in commands:
        step = client.do(command)
        steps.append(step)
        if "sent" in step:
            sent = step["sent"]
            assert isinstance(sent, str)
            lamp.receive(sent.encode())
            for answer in lamp.answers:
                steps.append(client.do("answer " + answer.decode()))
            lamp.answers.clear()
    client.close()
    return steps


def main() -> None:
    with tempfile.TemporaryDirectory() as folder:
        program = build(Path(folder))
        lamps = {name: record_lamp(program, support) for name, support in LAMPS.items()}
        client = Client(program)
        levels = [
            client.do(f"level {level * 0x010101}")["value"] for level in range(256)
        ]
        client.close()
    recording = {"commit": COMMIT, "lamps": lamps, "brightness of a level": levels}
    text = json.dumps(recording, indent=1) + "\n"
    (HERE.parent / "recording.json").write_text(text, encoding="utf-8")


if __name__ == "__main__":
    main()
