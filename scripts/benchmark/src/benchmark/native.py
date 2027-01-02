"""Gets the senders that no Python package has, and builds the small library that calls
them. All of it stays in the folder .build of this project."""

import ctypes
import importlib.util
import os
import platform
import shutil
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path
from types import ModuleType
from typing import Protocol, cast

ROOT = Path(__file__).resolve().parents[2]
REPOSITORY = ROOT.parents[1]
BUILD = ROOT / ".build"
HARNESS = ROOT / "native"
QT = "6.8.3"


@dataclass(frozen=True)
class Source:
    """A repository at a commit. Git checks that the files are those of the commit."""

    url: str
    commit: str
    folders: tuple[str, ...]


SOURCES = {
    "openpixelcontrol": Source(
        "https://github.com/zestyping/openpixelcontrol",
        "f97b10278a13efe835030e12c2392fe2eccbe09f",
        ("python", "src"),
    ),
    "qlcplus": Source(
        "https://github.com/mcallegari/qlcplus",
        "20e54a5145d404cf7f98718255ba75ab2b681367",
        ("plugins/E1.31", "plugins/artnet/src"),
    ),
    "ola": Source(
        "https://github.com/OpenLightingProject/ola",
        "3f870a79b69e08a8553df360c82635113c192504",
        ("libs/acn", "include", "common"),
    ),
}

_OLA_FILES = """
libs/acn: BaseInflator CID CIDImpl DMPAddress DMPPDU E131PDU E131Sender PDU
libs/acn: PreamblePacker RootPDU RootSender UDPTransport
common/base: Flags Logging SysExits
common/file: Util
common/io: Descriptor IOQueue IOStack IOUtils
common/math: Random
common/network: IPV4Address NetworkUtils Socket SocketAddress SocketCloser SocketHelper
common/strings: Format Utils
common/utils: Clock DmxBuffer StringUtils
"""

# The sender of a case, and the library that has it.
LIBRARIES = {
    "QLC+": "qlcplus",
    "OLA": "ola",
    "openpixelcontrol (C)": "openpixelcontrol",
}


def fetch(name: str) -> Path:
    source = SOURCES[name]
    folder = BUILD / "sources" / f"{name}-{source.commit[:12]}"
    if not folder.exists():
        partial = folder.with_suffix(".partial")
        shutil.rmtree(partial, ignore_errors=True)
        partial.mkdir(parents=True)
        for command in (
            ["init", "--quiet"],
            ["remote", "add", "origin", source.url],
            ["sparse-checkout", "set", *source.folders],
            [
                "fetch",
                "--quiet",
                "--depth=1",
                "--filter=blob:none",
                "origin",
                source.commit,
            ],
            ["checkout", "--quiet", source.commit],
        ):
            subprocess.run(["git", "-C", str(partial), *command], check=True)
        partial.rename(folder)
    return folder


def build(name: str) -> Path:
    """The shared library around one of the sources, made when it isn't there."""
    library = BUILD / f"lib{name}.so"
    harness = [HARNESS / "harness.h", *HARNESS.rglob(f"{name}.cpp")]
    newest = max(path.stat().st_mtime for path in harness)
    if library.exists() and library.stat().st_mtime > newest:
        return library
    source = fetch(name)
    command = ["g++", "-O2", "-std=c++17", "-fPIC", "-shared", "-w", f"-I{HARNESS}"]
    match name:
        case "qlcplus":
            qt = _qt()
            sacn, artnet = source / "plugins/E1.31", source / "plugins/artnet/src"
            command += [
                f"-I{qt}/include{part}" for part in ("", "/QtCore", "/QtNetwork")
            ]
            command += ["-DQT_NO_DEBUG", f"-I{sacn}", f"-I{artnet}"]
            command += [f"{sacn}/e131packetizer.cpp", f"{artnet}/artnetpacketizer.cpp"]
            command += [
                f"-L{qt}/lib",
                f"-Wl,-rpath,{qt}/lib",
                "-lQt6Core",
                "-lQt6Network",
            ]
        case "ola":
            shim = HARNESS / "shim"
            command += [
                "-DHAVE_CONFIG_H",
                f"-I{shim}",
                f"-I{source}",
                f"-I{source}/include",
            ]
            for line in _OLA_FILES.split("\n"):
                folder, _, files = line.partition(":")
                command += [f"{source}/{folder}/{file}.cpp" for file in files.split()]
        case _:
            client = BUILD / "opc_client.o"
            files = f"{source}/src"
            compile_client = [
                "gcc",
                "-O2",
                "-fPIC",
                "-w",
                "-c",
                f"{files}/opc_client.c",
            ]
            subprocess.run([*compile_client, "-o", str(client)], check=True)
            command += [f"-I{files}", str(client)]
    partial = library.with_suffix(".partial")
    command += [f"{HARNESS}/{name}.cpp", "-Wl,-z,defs", "-o", str(partial)]
    subprocess.run(command, check=True)
    gcc = subprocess.run(
        ["g++", "--version"], check=True, capture_output=True, text=True
    )
    (BUILD / "compiler").write_text(gcc.stdout.splitlines()[0])
    partial.rename(library)
    return library


def build_recorder() -> None:
    """native/bench/receiver, as its README builds it, unless it is there already."""
    native = REPOSITORY / "native"
    program = native / "target/release/ledfx-receiver"
    sources = (native / "bench/receiver").glob("*.rs")
    newest = max(path.stat().st_mtime for path in sources)
    if program.exists() and program.stat().st_mtime > newest:
        return
    subprocess.run(
        ["cargo", "build", "--locked", "--release", "--bin", "ledfx-receiver"],
        check=True,
        cwd=REPOSITORY / "native",
        env={**os.environ, "PYO3_PYTHON": sys.executable},
    )


def compiler() -> str:
    """What built the senders in C and C++."""
    note = BUILD / "compiler"
    return note.read_text() if note.exists() else "none"


def _qt() -> Path:
    """Qt's own build of its base module, without installing Qt."""
    arm = platform.machine() == "aarch64"
    folder = BUILD / "qt"
    qt = folder / QT / ("gcc_arm64" if arm else "gcc_64")
    if not qt.exists():
        subprocess.run(
            [
                *(sys.executable, "-m", "aqt", "install-qt"),
                *("linux_arm64" if arm else "linux", "desktop", QT),
                "linux_gcc_arm64" if arm else "linux_gcc_64",
                *("--archives", "qtbase", "icu", "--outputdir", str(folder)),
            ],
            check=True,
            cwd=BUILD,
        )
    return qt


class _Client(Protocol):
    _socket: object

    def put_pixels(self, pixels: list[list[int]], channel: int = 0) -> bool: ...
    def disconnect(self) -> None: ...


class _OpcModule(Protocol):
    def Client(self, server_ip_port: str) -> _Client: ...


def opc_py() -> _OpcModule:
    """openpixelcontrol's Python client: one file, in no package."""
    path = fetch("openpixelcontrol") / "python/opc.py"
    spec = importlib.util.spec_from_file_location("opc", path)
    if spec is None or spec.loader is None:
        raise ImportError(str(path))
    module: ModuleType = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return cast(_OpcModule, cast(object, module))


class Library:
    """A sender of native/*.cpp."""

    def __init__(self, sender: str, protocol: str, host: str, port: int) -> None:
        library = ctypes.CDLL(str(BUILD / f"lib{LIBRARIES[sender]}.so"))
        pointer = ctypes.c_void_p
        open_ = library[f"{protocol}_open"]
        open_.argtypes, open_.restype = [ctypes.c_char_p, ctypes.c_int], pointer
        self._close = library[f"{protocol}_close"]
        self._close.argtypes, self._close.restype = [pointer], None
        self._time = library[f"{protocol}_time"]
        self._time.argtypes = [
            *(pointer, ctypes.c_bool, ctypes.c_char_p, ctypes.c_char_p),
            *(ctypes.c_size_t, ctypes.c_long),
        ]
        self._time.restype = ctypes.c_double
        self._failed = library[f"{protocol}_failed"]
        self._failed.argtypes, self._failed.restype = [pointer], ctypes.c_long
        self._sender: int = open_(host.encode(), port)

    def time(self, discard: bool, even: bytes, odd: bytes, loops: int) -> float:
        """Seconds for so many frames, as native/harness.h says."""
        return float(self._time(self._sender, discard, even, odd, len(even), loops))

    @property
    def failed(self) -> int:
        """How many frames it could not send."""
        return int(self._failed(self._sender))

    def close(self) -> None:
        self._close(self._sender)
