"""The commands: senders compares libraries, releases our own versions."""

from __future__ import annotations

import argparse
import datetime
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
from collections.abc import Container
from importlib.metadata import version
from multiprocessing import get_context
from multiprocessing.connection import Connection
from pathlib import Path
from typing import TYPE_CHECKING, TypedDict

from benchmark import native, network
from benchmark.cases import (
    ALL_OURS,
    OURS,
    OURS_SYNC,
    PARTS,
    PLAIN,
    PROTOCOLS,
    SENDERS,
    SLOWED,
    SLOWER,
    STREAMS,
    Case,
    Part,
    all_cases,
)
from benchmark.faults import SPREAD

if TYPE_CHECKING:
    from benchmark.pictures import Given
    from benchmark.results import Results

REPOSITORY = native.REPOSITORY
CHANGED = "-changed"


class Wired(TypedDict):
    """What one frame of a sender is on the wire."""

    packets: int
    bytes: int
    to_light: int
    # SHA-256 of the packets, one after the other.
    digest: str
    # What the dummy cards are given for it, by the name of the card in network.CARDS.
    to_card: dict[str, int]


def senders() -> None:
    """Compare the senders of each protocol. Before a full run every sender goes once
    through all checks, which takes about 15 minutes."""
    parser = _parser(senders.__doc__ or "")
    parser.add_argument(
        "--python-only",
        action="store_true",
        help="leave out QLC+, OLA and the C client",
    )
    parser.add_argument(
        "--quick", action="store_true", help="only the checks before a full run"
    )
    parser.add_argument(
        "--part",
        action="append",
        default=[],
        choices=PARTS,
        help="only this part of the measuring; the folder of --into keeps the others",
    )
    parser.add_argument(
        "--like",
        type=Path,
        metavar="FOLDER",
        help="stop after the checks if a sender that isn't ours differs from these"
        " earlier results by more than --within",
    )
    parser.add_argument(
        "--within",
        type=float,
        default=1.5,
        metavar="TIMES",
        help="how many times as fast or slow is still alike (%(default)g)",
    )
    arguments = parser.parse_args()
    cases = _chosen(arguments, all_cases())
    cases = _built(cases, arguments.python_only)
    native.build_recorder()
    commit = _commit()
    package = _Package(commit, _install(".", commit))
    _enter_network()
    from benchmark import report
    from benchmark.results import Results

    run = _Run(arguments)
    full = not (arguments.only or arguments.sender or arguments.part)
    if arguments.quick or full:
        stamp = _now().strftime("%Y-%m-%d-%H%M")
        checks = Results(native.ROOT / "results" / f"checks-{stamp}")
        run.check(package, checks, cases)
        found = [f"{case.name}: {fault}" for case, fault in checks.faults()]
        found += run.slowed(package)
        if arguments.like:
            found += checks.unlike(Results(arguments.like), arguments.within)
        if found:
            raise SystemExit(
                "\n".join([f"Mend this first, see {checks.folder}:", *found])
            )
        _say("Every sender went through the checks.")
        if arguments.quick:
            return
    results = Results(run.folder("senders"))
    run.all(package, results, cases, arguments.part or PARTS)
    _show(results.folder, report.table(results))


def tables() -> None:
    """Make the tables of a folder of results again, without measuring."""
    parser = argparse.ArgumentParser(description=tables.__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument(
        "--spread",
        type=float,
        default=SPREAD * 100,
        metavar="PERCENT",
        help="leave out what differs by more between its rounds (%(default)g)",
    )
    arguments = parser.parse_args()
    from benchmark import report
    from benchmark.results import Results

    table = report.table(Results(arguments.folder), arguments.spread / 100)
    _show(arguments.folder, table)


def prepare() -> None:
    """Build all that senders needs, and measure nothing."""
    parser = argparse.ArgumentParser(description=prepare.__doc__)
    parser.add_argument(
        "versions", nargs="*", help="of ours that releases will need from PyPI"
    )
    arguments = parser.parse_args()
    for name in arguments.versions:
        _install(name, name)
    _built(all_cases(), python_only=False)
    native.build_recorder()
    _install(".", _commit())


def releases() -> None:
    """Compare versions of led-protocols, from 0.12.0 on, with the first one. They have to
    send the same bytes."""
    parser = _parser(releases.__doc__ or "")
    parser.add_argument(
        "versions", nargs="+", help="versions on PyPI, oldest first; . is this checkout"
    )
    arguments = parser.parse_args()
    # 0.12.0 can't send sACN without sync packets.
    cases = [
        case
        for case in all_cases()
        if case.sender == (OURS_SYNC if case.protocol == "sacn" else OURS)
    ]
    cases = _chosen(arguments, cases)
    native.build_recorder()
    packages = []
    for name in arguments.versions:
        label = _commit() if name == "." else name
        packages.append(_Package(label, _install(name, label)))
    _enter_network()
    from benchmark import report
    from benchmark.results import Results

    run = _Run(arguments)
    folder = run.folder("releases")
    pairs = [(package, Results(folder / package.version)) for package in packages]
    run.look(pairs, cases, PARTS)
    if found := run.different(pairs, cases):
        raise SystemExit("\n".join(["They don't send the same:", *found]))
    run.measure(pairs, cases)
    run.calls(pairs, cases)
    _show(folder, report.compare([results for _, results in pairs]))


def _show(folder: Path, table: str) -> None:
    (folder / "table.md").write_text(table)
    print(f"{table}\n{folder}")


def _enter_network() -> None:
    if network.RECEIVE_BUFFER < network.ENOUGH:
        _say("net.core.rmem_max is small, so packets will be lost: see README.md")
    network.isolate()
    for bad in network.BAD:  # Better now than after an hour.
        network.worsen(bad, seed=1)
    network.worsen("none", seed=0)


def _parser(description: str) -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=description)
    parser.add_argument(
        "--only",
        action="append",
        default=[],
        metavar="PROTOCOL/LEDS/SENDER",
        help="a case, or the start of its name, as sacn or ddp/1000",
    )
    parser.add_argument(
        "--sender",
        action="append",
        default=[],
        choices=list(SENDERS),
        metavar="NAME",
        help="only this sender",
    )
    parser.add_argument("--rounds", type=int, default=3, help="of all the cases")
    parser.add_argument(
        "--processes", type=int, default=3, help="for each case in each round"
    )
    parser.add_argument(
        "--cores", help="one for the sender and one for the light, as 2,4"
    )
    parser.add_argument(
        "--stop-above",
        type=float,
        metavar="LOAD",
        help="stop when the load average is higher, as others use the computer then;"
        " the benchmark itself makes up to 6",
    )
    parser.add_argument(
        "--into",
        type=Path,
        metavar="FOLDER",
        help="the results of an earlier run: these replace those of the same cases",
    )
    return parser


def _chosen(arguments: argparse.Namespace, cases: list[Case]) -> list[Case]:
    only: list[str] = arguments.only
    senders: list[str] = arguments.sender
    chosen = [
        case
        for case in cases
        if (not senders or case.sender in senders)
        and (
            not only
            or any(f"{case.name}/".startswith(f"{one.rstrip('/')}/") for one in only)
        )
    ]
    if not chosen:
        raise SystemExit("There is no such case")
    return chosen


def _built(cases: list[Case], python_only: bool) -> list[Case]:
    """The cases whose sender is here, after building the ones that need it."""
    missing = set()
    for sender in sorted({case.sender for case in cases}):
        source = SENDERS[sender].source
        if source is None:
            continue
        try:
            if python_only and sender in native.LIBRARIES:
                raise OSError("left out")
            if sender in native.LIBRARIES:
                native.build(source)
            else:
                native.fetch(source)
        except (OSError, subprocess.CalledProcessError) as error:
            print(f"Without {sender}: {error}", file=sys.stderr)
            missing.add(sender)
    return [case for case in cases if case.sender not in missing]


def _install(name: str, label: str) -> Path:
    """Put a version of our library in a folder of its own."""
    uv = os.environ.get("UV", "uv")
    native.BUILD.mkdir(exist_ok=True)
    folder = native.BUILD / "ours" / label
    if folder.exists() and not label.endswith(CHANGED):
        return folder
    shutil.rmtree(folder, ignore_errors=True)
    if name == ".":
        wheels = native.BUILD / "wheels"
        shutil.rmtree(wheels, ignore_errors=True)
        command = [uv, "build", "--wheel", "--python", sys.executable]
        subprocess.run(
            [*command, "--out-dir", str(wheels), str(REPOSITORY)], check=True
        )
        package = str(next(wheels.glob("*.whl")))
    else:
        if tuple(map(int, name.split("."))) < (0, 12):
            raise SystemExit("Versions before 0.12.0 have other calls and another name")
        package = f"led-protocols=={name}"
    subprocess.run(
        [
            *(uv, "pip", "install", "--python", sys.executable, "--no-deps"),
            *("--only-binary=:all:", "--exclude-newer", _now().isoformat()),
            *("--target", str(folder), package),
        ],
        check=True,
    )
    return folder


def _commit() -> str:
    """The last commit that changed the library itself."""

    def git(*command: str) -> str:
        return subprocess.run(
            ["git", "-C", str(REPOSITORY), *command],
            check=True,
            capture_output=True,
            text=True,
        ).stdout.strip()

    library = ("--", "src", "native/src", "native/Cargo.toml", "native/Cargo.lock")
    changed = git("status", "--porcelain", *library)
    commit = git("log", "-1", "--format=%h", "--abbrev=12", *library)
    return commit + (CHANGED if changed else "")


def _now() -> datetime.datetime:
    return datetime.datetime.now(datetime.UTC)


class _Package:
    """A version of our library, and the folder that has it."""

    def __init__(self, version: str, folder: Path) -> None:
        self.version = version
        self.environment = {**os.environ, "PYTHONPATH": str(folder)}
        self.folder = folder


class _Run:
    def __init__(self, arguments: argparse.Namespace) -> None:
        self._rounds: int = arguments.rounds
        self._processes: int = arguments.processes
        self._into: Path | None = arguments.into
        self._stop_above: float | None = arguments.stop_above
        self._some = bool(arguments.only)
        self._wires: dict[tuple[str, str], Wired] = {}
        if arguments.cores:
            first, second = map(int, arguments.cores.split(","))
            self._cores = first, second
        else:
            self._cores = _idle_cores()

    def folder(self, command: str) -> Path:
        stamp = _now().strftime("%Y-%m-%d-%H%M")
        return self._into or native.ROOT / "results" / f"{command}-{stamp}"

    def check(self, package: _Package, results: Results, cases: list[Case]) -> None:
        """Each case once. Of all cases only the smallest and the largest frame of each
        sender, and the one that a light shows."""
        chosen = []
        for case in cases:
            protocol = PROTOCOLS[case.protocol]
            few = (protocol.leds[0], protocol.leds[-1], protocol.light)
            if self._some or case.leds in few:
                chosen.append(case)
        quick = argparse.Namespace(
            rounds=1,
            processes=1,
            into=None,
            only=[],
            stop_above=self._stop_above,
            cores=",".join(map(str, self._cores)),
        )
        _Run(quick).all(package, results, chosen, PARTS, only_good=True)

    def all(
        self,
        package: _Package,
        results: Results,
        cases: list[Case],
        parts: Container[Part],
        only_good: bool = False,
    ) -> None:
        self.look([(package, results)], cases, parts)
        if "speed" in parts:
            self.measure([(package, results)], cases)
        if "calls" in parts:
            self.calls([(package, results)], cases)
        if "steady" in parts:
            self.steady(package, results, cases, only_good)

    def look(
        self,
        pairs: list[tuple[_Package, Results]],
        cases: list[Case],
        parts: Container[Part],
    ) -> None:
        """Whether each case works. Its old results go."""
        for case in cases:
            for package, results in pairs:
                results.forget(case, parts)
                self._look(case, package, results)

    def measure(self, pairs: list[tuple[_Package, Results]], cases: list[Case]) -> None:
        """Every case as fast as it goes, with each of the packages in turn and round
        after round, so that a busy minute doesn't hit one of them alone."""
        for number in range(1, self._rounds + 1):
            for case in cases:
                for package, results in pairs:
                    if results.failure(case) is None:
                        _say(f"Round {number} of {self._rounds}: {case.name}")
                        self._measure(case, package, results, number)
            self._watch(pairs, cases)

    def _look(self, case: Case, package: _Package, results: Results) -> None:
        wired = _look(case, package.folder)
        if isinstance(wired, str):
            results.fail(case, wired)
        else:
            self._wires[package.version, case.name] = wired

    def _measure(
        self, case: Case, package: _Package, results: Results, number: int
    ) -> None:
        self._quiet()
        with tempfile.TemporaryDirectory() as folder:
            counts, result = Path(folder) / "counts", Path(folder) / "result.json"
            counts.touch()
            done = subprocess.run(
                [
                    *(sys.executable, "-m", "benchmark.measure", "--case", case.name),
                    *("--core", str(self._cores[1]), "--counts", str(counts)),
                    *("--processes", str(self._processes), "--values", "3"),
                    *("--warmups", "1", "--min-time", "0.03", "--quiet"),
                    *("--affinity", str(self._cores[0])),
                    *("--inherit-environ", "PYTHONPATH", "--output", str(result)),
                ],
                check=False,
                env=package.environment,
            )
            if done.returncode:
                results.fail(case, "it ended with an error")
                return
            from benchmark import report

            report.save(
                result,
                results.speed_file(case, number),
                self._wires[package.version, case.name],
                [json.loads(line) for line in counts.read_text().splitlines()],
                _version(case.sender, package),
            )

    def calls(self, pairs: list[tuple[_Package, Results]], cases: list[Case]) -> None:
        """One call at a time, at 60 frames a second."""
        from benchmark.calls import LARGEST

        for number in range(1, self._rounds + 1):
            for case in cases:
                for package, results in pairs:
                    if case.leds > LARGEST or results.failure(case) is not None:
                        continue
                    _say(f"Round {number} of {self._rounds}: {case.name}, single calls")
                    self._calls(case, package, results, number)
            self._watch(pairs, cases)

    def _calls(
        self, case: Case, package: _Package, results: Results, number: int
    ) -> None:
        from benchmark import calls

        self._quiet()
        try:
            one = calls.run(
                case,
                self._wires[package.version, case.name]["to_card"].get("offload"),
                self._cores,
                package.environment,
                _version(case.sender, package),
            )
            results.save_calls(one, number)
        except subprocess.CalledProcessError:
            results.fail(case, "it ended with an error in single calls")

    def different(
        self, pairs: list[tuple[_Package, Results]], cases: list[Case]
    ) -> list[str]:
        """The cases in which not all packages send the same bytes."""
        found = []
        for case in cases:
            wires = [self._wires.get((one.version, case.name)) for one, _ in pairs]
            digests = {wired["digest"] if wired else None for wired in wires}
            if len(digests) > 1 or None in digests:
                found.append(case.name)
        return found

    def slowed(self, package: _Package) -> list[str]:
        """Whether the results show a sender that wastes a known time in each call."""
        cases = [Case("ddp", 170, PLAIN), Case("ddp", 170, SLOWED)]
        with tempfile.TemporaryDirectory() as folder:
            from benchmark.results import Results

            results = Results(Path(folder))
            self.all(package, results, cases, ("speed", "calls"))
            both = [results.medians(case) for case in cases]
        found = []
        for name, usual in both[0].items():
            more = both[1].get(name, 0) - usual
            _say(f"Slowed by {SLOWER * 1e6:.0f} µs, {name}: {more * 1e6:.1f} µs more")
            if not 0.75 * SLOWER < more < 1.5 * SLOWER:
                found.append(
                    f"a sender slowed by {SLOWER * 1e6:.0f} µs came out"
                    f" {more * 1e6:.1f} µs slower ({name})"
                )
        return found

    def _quiet(self) -> None:
        load = float(Path("/proc/loadavg").read_text().split()[0])
        if self._stop_above is not None and load > self._stop_above:
            raise SystemExit(f"Stopped: the load average is {load}")

    def _watch(self, pairs: list[tuple[_Package, Results]], cases: list[Case]) -> None:
        """After a round: stop if more goes wrong than single cases.

        On a quiet computer a tenth can differ between the rounds, as where a process
        lies in memory changes its times.
        """
        for _, results in pairs:
            wrong = {case for case, _ in results.faults()} & set(cases)
            if len(wrong) > max(3, len(cases) // 4):
                names = sorted(case.name for case in wrong)
                text = "\n".join([f"Stopped: {len(names)} cases are wrong", *names])
                raise SystemExit(text)

    def steady(
        self,
        package: _Package,
        results: Results,
        cases: list[Case],
        only_good: bool = False,
    ) -> None:
        """The cases at 60 frames a second, over each kind of network."""
        for number in range(1, self._rounds + 1):
            for case in cases:
                protocol = PROTOCOLS[case.protocol]
                sizes = (protocol.light, *protocol.large)
                # Floats change the work of the sender, but nothing on the network.
                if case.sender in STREAMS or case.floats or case.leds not in sizes:
                    continue
                if results.failure(case) is not None:
                    continue
                every = case.leds == protocol.light and not only_good
                for bad in network.BAD if every else ("none",):
                    _say(f"Round {number} of {self._rounds}: {case.name}, {bad}")
                    self._steady(case, bad, package, results, number)

    def _steady(
        self, case: Case, bad: str, package: _Package, results: Results, number: int
    ) -> None:
        from benchmark import steady

        self._quiet()
        network.worsen(bad, seed=number)
        try:
            one = steady.run(
                case,
                bad,
                self._wires[package.version, case.name]["to_light"],
                self._cores,
                package.environment,
                _version(case.sender, package),
            )
            results.save_steady(one, number)
        except subprocess.CalledProcessError:
            results.fail(case, f"it ended with an error at 60 frames a second, {bad}")
        finally:
            network.worsen("none", seed=0)


def _version(sender: str, package: _Package) -> str:
    """The version on PyPI, or the commit that it was built from."""
    if sender in ALL_OURS:
        return package.version
    if sender == SLOWED:
        return "none"
    about = SENDERS[sender]
    if about.package is not None:
        return version(about.package)
    if about.source is not None:
        return native.SOURCES[about.source].commit[:12]
    return "none"


def _say(text: str) -> None:
    print(f"{_now().astimezone():%H:%M:%S} {text}", file=sys.stderr, flush=True)


def _look(case: Case, package: Path) -> Wired | str:
    """Send one frame, and check that a light would show it. Or say why it doesn't."""
    context = get_context("fork")
    mine, theirs = context.Pipe()
    child = context.Process(target=_look_inside, args=(case, package, theirs))
    child.start()
    theirs.close()
    try:
        wired: Wired | str = mine.recv()
    except EOFError:
        wired = "it crashed"
    child.join()
    return wired


def _look_inside(case: Case, package: Path, pipe: Connection) -> None:
    sys.path.insert(0, str(package))
    from benchmark.adapters import open_sender
    from benchmark.pictures import given, picture
    from benchmark.receivers import Sink, Wire, listen, port_of
    from benchmark.shown import shows

    stream = case.sender in STREAMS
    port = port_of(case)
    # Somebody has to listen: a sender may give up when nobody does.
    sink = Sink(port, core=min(os.sched_getaffinity(0))) if stream else None
    listener = None if stream else listen(port)
    frame = given(case.leds, 0, case.floats)
    try:
        if "make" in case.kinds:
            maker = open_sender(case, network.LOOPBACK, discard=True)
            maker.run(lambda: maker.send(frame))
            maker.close()
        to_card: dict[str, int] = {
            name: _give(case, card, frame)
            for name, card in network.CARDS.items()
            if name in case.kinds
        }
        sender = open_sender(case, network.LOOPBACK)
        wire = Wire()
        sender.run(lambda: sender.send(frame))
    except (AttributeError, ImportError, OSError, TypeError, ValueError) as error:
        pipe.send(repr(error))
        return
    packets = wire.packets(port)
    to_light = [data for address, data in packets if address == "127.0.0.1"]
    content = [b"".join(to_light)] if stream else to_light
    if not shows(case.protocol, content, picture(case.leds, 0)):
        pipe.send("the light would not show the frame")
        return
    pipe.send(
        Wired(
            packets=len(packets),
            bytes=sum(len(data) for _, data in packets),
            to_light=len(to_light),
            digest=hashlib.sha256(b"".join(data for _, data in packets)).hexdigest(),
            to_card=to_card,
        )
    )
    sender.close()
    wire.close()
    if sink is not None:
        sink.stop()
    if listener is not None:
        listener.close()


def _give(case: Case, card: network.Card, frame: Given) -> int:
    """How many packets a card is given for one frame."""
    from benchmark.adapters import open_sender

    before = network.given()
    sender = open_sender(case, card.receiver)
    sender.run(lambda: sender.send(frame))
    count = network.given() - before
    sender.close()
    return count


def _idle_cores() -> tuple[int, int]:
    """Two physical cores that did the least in the last second."""

    def idle() -> dict[int, int]:
        lines = Path("/proc/stat").read_text().splitlines()
        return {
            int(line.split()[0][3:]): int(line.split()[4])
            for line in lines
            if line.startswith("cpu") and line[3].isdigit()
        }

    before = idle()
    time.sleep(1)
    after = idle()
    rest: dict[tuple[int, ...], int] = {}
    for cpu in os.sched_getaffinity(0):
        siblings = Path(
            f"/sys/devices/system/cpu/cpu{cpu}/topology/thread_siblings_list"
        )
        pair = _cpu_list(siblings.read_text()) if siblings.exists() else (cpu,)
        rest[pair] = min(after[one] - before[one] for one in pair)
    best = sorted(rest, key=lambda pair: -rest[pair])
    if len(best) < 2:
        raise SystemExit("The sender and the light need a core each")
    return best[0][0], best[1][0]


def _cpu_list(text: str) -> tuple[int, ...]:
    cpus: list[int] = []
    for part in text.strip().split(","):
        first, _, last = part.partition("-")
        cpus.extend(range(int(first), int(last or first) + 1))
    return tuple(cpus)
