"""From the raw results to tables in Markdown."""

import os
import statistics
from collections.abc import Callable, Iterable, Mapping, Sequence
from importlib.metadata import version
from pathlib import Path
from typing import TypeVar

import pyperf

from benchmark import faults, native
from benchmark.calls import Calls
from benchmark.cases import (
    ALL_OURS,
    ALL_PLAIN,
    OURS,
    OURS_FLOATS,
    OURS_SYNC,
    PLAIN,
    PLAIN_FLOATS,
    PROTOCOLS,
    SENDERS,
    STREAMS,
    Case,
    Kind,
    Protocol,
    all_cases,
)
from benchmark.command import Wired
from benchmark.measure import Counted
from benchmark.network import BAD, RECEIVE_BUFFER, SEND_BUFFER
from benchmark.pace import MOVING
from benchmark.results import Results, Suites, summary, values
from benchmark.steady import Spread, Steady

# The benchmark makes a load of up to 6 by itself. What is well above is somebody else's.
OWN_LOAD = 7

# Said above the tables, as it decides the numbers of small frames.
TIMED = (
    "QLC+, OLA and openpixelcontrol (C) are timed in their own C++, and all others from"
    " Python, so that the cost of the call from Python is in their time. That is how each"
    " of them is used."
)

NOTES = {
    "(1)": "(1) It can't make packets without sending them.",
    "(2)": "(2) It uses TCP, over loopback, where the time has the receiving side in it."
    " So it can't be compared with the others.",
    "(3)": "(3) The rounds differ by too much to give a number.",
    "(4)": "(4) Nothing to compare with: a sender that could be the fastest is left out or"
    " wasn't measured.",
    "(5)": "(5) The rounds differ by more than 10 %, too much to give a number.",
    "\\*": "\\* The computer was busy with other work: see the load average above.",
}


def save(
    result: Path, to: Path, wired: Wired, counts: Sequence[Counted], version_: str
) -> None:
    """Write one round of a case, with all that a table needs. pyperf reads it too."""
    suite = pyperf.BenchmarkSuite.load(str(result))
    for bench in suite.get_benchmarks():
        kind = bench.get_name().rpartition("/")[2]
        mine = [one for one in counts if one["kind"] == kind]
        metadata: dict[str, str | int | float] = {
            "sender_version": version_,
            "numpy_version": version("numpy"),
            "compiler": native.compiler(),
            "receive_buffer": RECEIVE_BUFFER,
            "send_buffer": SEND_BUFFER,
            "threads": os.cpu_count() or 1,
            "packets": wired["packets"],
            "wire_bytes": wired["bytes"],
            "failed": sum(one["failed"] for one in mine),
            "reconnected": sum(max(0, one["connections"] - 1) for one in mine),
        }
        frames = sum(one["frames"] for one in mine)
        metadata["cpu"] = sum(one["cpu"] for one in mine) / frames
        if kind in wired["to_card"]:
            metadata["packets_expected"] = frames * wired["to_card"][kind]
            metadata["packets_given"] = sum(one["packets"] or 0 for one in mine)
        bench.update_metadata(metadata)
    partial = to.with_suffix(".partial")
    suite.dump(str(partial), replace=True)
    partial.rename(to)


def _time(seconds: float) -> str:
    micro = seconds * 1e6
    return f"{micro:,.0f}" if micro >= 100 else f"{micro:.3g}"


def _name(sender: str) -> str:
    return f"**{sender}**" if sender in ALL_OURS else sender


def _part(part: float) -> str:
    """A percentage that is 100 or 0 only when it is exactly that."""
    if part in (0, 1):
        return f"{part:.0%}"
    return f"{min(max(part, 0.0001), 0.9999):.2%}"


def _mark(loads: Iterable[float]) -> str:
    return "\\*" if max(loads, default=0) > OWN_LOAD else ""


def _rivals(ours: Case, libraries: bool) -> list[Case] | str:
    """Whom a row of ours is compared with, or what its cell says instead."""
    if ours.sender not in ALL_OURS or (libraries and ours.floats):
        return ""
    if libraries:
        rivals = set(PROTOCOLS[ours.protocol].senders) - {*ALL_OURS, *ALL_PLAIN}
        if rivals <= STREAMS:
            return "(2)" if rivals else ""
        rivals -= STREAMS
    else:
        rivals = {PLAIN_FLOATS if ours.floats else PLAIN}
    return [Case(ours.protocol, ours.leds, sender) for sender in rivals]


class _Speed:
    """A row of the first table."""

    def __init__(self, case: Case, rounds: Suites, spread: float) -> None:
        self.case = case
        self._rounds = rounds
        self._medians = summary(rounds).rounds
        self._values: Mapping[Kind, list[float]] = {
            kind: [value for one in values(rounds, kind) for value in one]
            for kind in self._medians
        }
        self._unsure = (
            "make" in self._medians and faults.differ(self._medians["make"]) > spread
        )
        self.main: Kind = "stream" if "stream" in self._medians else "offload"

    def median(self, kind: Kind) -> float:
        return statistics.median(self._values[kind])

    def _cell(self, kind: Kind) -> str:
        if kind not in self._values:
            return "(1)" if kind == "make" else "(2)"
        if kind == "make" and self._unsure:
            return "(3)"
        low, middle, high = statistics.quantiles(self._values[kind], n=4)
        mark = _mark(_loads(self._rounds))
        return f"{_time(middle)}{mark} ({_time(low)} to {_time(high)})"

    def factor(self, others: Mapping[Case, "_Speed"], libraries: bool) -> str:
        """How many times as fast as the fastest library, or as plain Python is."""
        cases = _rivals(self.case, libraries)
        if isinstance(cases, str):
            return cases
        # The fastest may be the one that is missing.
        if not all(case in others for case in cases):
            return "(4)"
        kinds: tuple[Kind, ...] = ("offload", "plain")
        return " / ".join(
            f"{min(others[case].median(kind) for case in cases) / self.median(kind):.2f}"
            for kind in kinds
        )

    def line(self, others: Mapping[Case, "_Speed"]) -> str:
        found = [
            bench.get_metadata()
            for suite in self._rounds
            for bench in suite.get_benchmarks()
            if bench.get_name().endswith(f"/{self.main}")
        ]
        cpu = statistics.median(float(each["cpu"]) for each in found)
        return _row(
            f"{self.case.leds:,}",
            _name(self.case.sender),
            self._cell("make"),
            self._cell(self.main) + (" (2)" if self.main == "stream" else ""),
            self._cell("plain"),
            self.factor(others, libraries=True),
            self.factor(others, libraries=False),
            f"{1 / self.median(self.main):,.0f}",
            _time(cpu),
            f"{int(found[0]['packets']):,}",
            f"{int(found[0]['wire_bytes']):,}",
        )


class _Calls:
    """A row of the table of single calls."""

    def __init__(self, case: Case, rounds: Sequence[Calls], spread: float) -> None:
        self.case = case
        self._seconds = [second for one in rounds for second in one["seconds"]]
        self._unsure = faults.calls_differ([one["seconds"] for one in rounds], spread)
        self._mark = _mark(one["load"] for one in rounds)

    def median(self) -> float:
        return statistics.median(self._seconds)

    def cells(self) -> tuple[str, str, str]:
        """In short, in full, and the slowest of a hundred."""
        if self._unsure:
            return "(5)", "(5)", "(5)"
        low, middle, high = statistics.quantiles(self._seconds, n=4)
        slow = statistics.quantiles(self._seconds, n=100)[-1]
        full = f"{_time(middle)}{self._mark} ({_time(low)} to {_time(high)})"
        return _time(middle), full, _time(slow)

    def factor(self, others: Mapping[Case, "_Calls"], libraries: bool) -> str:
        rivals = _rivals(self.case, libraries)
        if isinstance(rivals, str):
            return rivals
        found = [others[case] for case in rivals if case in others]
        if len(found) < len(rivals):
            return "(4)"
        if any(row._unsure for row in (self, *found)):
            return "(5)"
        return f"{min(row.median() for row in found) / self.median():.2f}"


def _row(*cells: str) -> str:
    return f"| {' | '.join(cells)} |"


def _loads(rounds: Suites) -> list[float]:
    return [
        float(run.get_metadata()["load_avg_1min"])
        for suite in rounds
        for bench in suite.get_benchmarks()
        for run in bench.get_runs()
        if "load_avg_1min" in run.get_metadata()
    ]


def table(results: Results, spread: float = faults.SPREAD) -> str:
    """Three tables for each protocol, and what was left out of them and why."""
    wrong = list(results.faults(spread))
    bad = {case for case, _ in wrong}
    good = [case for case in all_cases() if case not in bad]
    speeds = {case: each for case in good if (each := results.speeds(case))}
    steady = [one for case in good for one in results.steady(case)]
    if not speeds:
        reasons = "\n".join(f"{case.name}: {reason}" for case, reason in wrong)
        raise SystemExit(f"Nothing to show\n{reasons}")
    every = {case: _Speed(case, rounds, spread) for case, rounds in speeds.items()}
    single = {
        case: _Calls(case, rounds, spread)
        for case in every
        if (rounds := results.calls(case))
    }
    lines = [*_about(speeds, steady), "", "### In short", "", TIMED]
    if single:
        lines += [
            "",
            (
                "Microseconds for one frame at 60 frames a second, when the program sleeps"
                " in between:"
            ),
            "",
            *_short(
                single,
                lambda row: row.cells()[0],
                lambda row, libraries: row.factor(single, libraries),
            ),
        ]
    lines += [
        *("", "Microseconds for a frame, one right after the other:", ""),
        *_short(
            every,
            lambda row: _time(row.median(row.main)),
            lambda row, libraries: row.factor(every, libraries),
        ),
    ]
    for name, protocol in PROTOCOLS.items():
        rows = [row for case, row in every.items() if case.protocol == name]
        if not rows:
            continue
        rows.sort(key=lambda row: (row.case.leds, row.median(row.main)))
        runs = [one for one in steady if Case.parse(one["case"]).protocol == name]
        lines += [
            *("", f"### {protocol.title}"),
            *_single(
                [row for case, row in single.items() if case.protocol == name], single
            ),
            *("", "As fast as it goes:", ""),
            (
                "| LEDs | Sender | Making, µs | Sending, µs | Sending without offload, µs"
                " | Times as fast as the fastest library, with / without offload"
                " | Times as fast as plain Python"
                " | Frames a second | CPU, µs | Packets | Bytes |"
            ),
            (
                "| ---: | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |"
                " ---: |"
            ),
            *(row.line(every) for row in rows),
            *_jitter(runs),
            *_lights(protocol, runs),
        ]
        shown = {row.case.sender for row in rows}
        if streams := [one for one in protocol.senders if one in STREAMS & shown]:
            lines += ["", f"{' and '.join(streams)}: not in the last two tables (2)."]
    if wrong:
        lines += ["", "### Left out", ""]
        lines += [f"- {case.name}: {reason}" for case, reason in wrong]
    text = "\n".join(lines) + "\n"
    notes = [note for mark, note in NOTES.items() if mark in text]
    return text + "".join(["\n", *(f"- {note}\n" for note in notes)] if notes else [])


R = TypeVar("R", _Speed, _Calls)


def _short(
    rows: Mapping[Case, R],
    value: Callable[[R], str],
    factor: Callable[[R, bool], str],
) -> list[str]:
    """One table of all protocols: the time to send a frame, and the factors."""
    sizes = sorted({case.leds for case in rows})
    lines = [
        _row("Protocol", "Sender", *(f"{leds:,} LEDs" for leds in sizes)),
        _row("---", "---", *("---:" for _ in sizes)),
    ]
    factors = (
        (OURS, True, "*times as fast as the fastest library*"),
        (OURS, False, "*times as fast as plain Python*"),
        (OURS_FLOATS, False, "*the same with float32*"),
    )
    for name, protocol in PROTOCOLS.items():
        title = protocol.title
        for sender in protocol.senders:
            found = [rows.get(Case(name, leds, sender)) for leds in sizes]
            if not any(found):
                continue
            mark = " (2)" if sender in STREAMS else ""
            times = [value(row) if row else "" for row in found]
            lines.append(_row(title, _name(sender) + mark, *times))
            title = ""
        for sender, libraries, text in factors:
            mine = [rows.get(Case(name, leds, sender)) for leds in sizes]
            cells = [factor(row, libraries) if row else "" for row in mine]
            if any(cells):
                lines.append(_row("", text, *cells))
    return lines


def _single(rows: list[_Calls], every: Mapping[Case, _Calls]) -> list[str]:
    if not rows:
        return []
    lines = []
    for row in sorted(rows, key=lambda row: (row.case.leds, row.median())):
        mark = " (2)" if row.case.sender in STREAMS else ""
        _, full, slow = row.cells()
        factors = (
            row.factor(every, libraries=True),
            row.factor(every, libraries=False),
        )
        lines.append(
            _row(
                f"{row.case.leds:,}",
                _name(row.case.sender),
                full + mark,
                slow,
                *factors,
            )
        )
    return [
        *("", "One call at 60 frames a second:", ""),
        (
            "| LEDs | Sender | Sending, µs | Slowest of a hundred, µs"
            " | Times as fast as the fastest library | Times as fast as plain Python |"
        ),
        "| ---: | --- | ---: | ---: | ---: | ---: |",
        *lines,
    ]


def _about(speeds: Mapping[Case, Suites], steady: Sequence[Steady]) -> list[str]:
    every = [suite for rounds in speeds.values() for suite in rounds]
    computers = {_computer(suite) for suite in every}
    if len(computers) > 1:
        raise SystemExit("\n".join(["Measured on different systems:", *computers]))
    loads = _loads(every) + [one["load"] for one in steady]
    lines = [
        *computers,
        f"- Load average while measuring: {min(loads):.1f} to {max(loads):.1f}",
        "",
        "| Sender | Version | Measured | Written in | License |",
        "| --- | --- | --- | --- | --- |",
    ]
    for sender, about in SENDERS.items():
        mine = [
            suite
            for case, rounds in speeds.items()
            if case.sender == sender
            for suite in rounds
        ]
        if not mine:
            continue
        versions = sorted(
            {
                str(bench.get_metadata()["sender_version"])
                for suite in mine
                for bench in suite.get_benchmarks()
            }
            - {"none"}
        )
        lines.append(
            _row(
                f"[{sender}]({about.url})",
                ", ".join(versions),
                _when(mine),
                about.language,
                about.license,
            )
        )
    return lines


def _computer(suite: pyperf.BenchmarkSuite) -> str:
    found = suite.get_benchmarks()[0].get_metadata()
    return "\n".join(
        [
            (
                f"- Computer: {found.get('cpu_model_name', 'unknown')},"
                f" {found['threads']} threads"
            ),
            f"- System: {found['platform']}",
            (
                f"- Python {str(found['python_version']).split()[0]},"
                f" NumPy {found['numpy_version']}"
            ),
            f"- Compiler of the senders in C and C++: {found['compiler']}",
            (
                f"- Largest receive buffer: {int(found['receive_buffer']):,} bytes"
                " (net.core.rmem_max)"
            ),
            (
                f"- Usual send buffer: {int(found['send_buffer']):,} bytes"
                " (net.core.wmem_default)"
            ),
        ]
    )


def _when(suites: Suites) -> str:
    dates = [date for suite in suites for date in suite.get_dates()]
    first, last = min(dates), max(dates)
    end = f"{last:%H:%M}" if first.date() == last.date() else f"{last:%Y-%m-%d %H:%M}"
    return f"{first:%Y-%m-%d %H:%M} to {end}"


def _grouped(runs: Iterable[Steady]) -> dict[tuple[int, str, str], list[Steady]]:
    """The rounds of each size, network and sender, in the order of the protocols."""
    groups: dict[tuple[int, str, str], list[Steady]] = {}
    for one in runs:
        case = Case.parse(one["case"])
        groups.setdefault((case.leds, one["network"], case.sender), []).append(one)
    return groups


def _jitter(runs: Sequence[Steady]) -> list[str]:
    lines = []
    for (leds, _, sender), group in sorted(
        _grouped(one for one in runs if one["between"]).items(),
        key=lambda item: item[0][0],
    ):
        between = [one["between"] for one in group if one["between"]]
        within = [one["within"] for one in group if one["within"]]
        complete = sum(one["complete"] or 0 for one in group) / (MOVING * len(group))
        mark = _mark(one["load"] for one in group)
        lines.append(
            _row(
                f"{leds:,}",
                _name(sender) + mark,
                *_cells(between),
                *_cells(within),
                _part(complete),
            )
        )
    if not lines:
        return []
    return [
        *("", "At 60 frames a second, in milliseconds:", ""),
        (
            "| LEDs | Sender | Between frames: median | p99 | maximum"
            " | First to last packet: median | p99 | maximum | Frames arrived whole |"
        ),
        "| ---: | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |",
        *lines,
    ]


def _cells(rounds: Sequence[Spread]) -> tuple[str, str, str]:
    """The middle of the rounds, and the worst of all of them for the maximum."""
    return (
        f"{statistics.median(one['median'] for one in rounds):.3f}",
        f"{statistics.median(one['p99'] for one in rounds):.3f}",
        f"{max(one['most'] for one in rounds):.3f}",
    )


def _lights(protocol: Protocol, runs: Sequence[Steady]) -> list[str]:
    lines = []
    networks = list(BAD)
    groups = _grouped(one for one in runs if one["whole"] is not None)
    for (_, network, sender), group in sorted(
        groups.items(), key=lambda item: networks.index(item[0][1])
    ):
        whole = sum(one["whole"] or 0 for one in group) / (MOVING * len(group))
        torn = statistics.mean(one["torn"] or 0 for one in group)
        wrong = [one["wrong"] or 0 for one in group]
        settled = [one["settled"] for one in group]
        late = [time for time in settled if time is not None]
        right = f"{max(late):,.0f} ms" if len(late) == len(settled) else "never"
        mark = _mark(one["load"] for one in group)
        lines.append(
            _row(
                network,
                _name(sender) + mark,
                _part(whole),
                _part(torn),
                f"{max(wrong):,}",
                right,
            )
        )
    if not lines:
        return []
    return [
        "",
        f"What a light of {protocol.light:,} LEDs shows of it:",
        "",
        (
            "| Network | Sender | Frames shown whole | Time with two frames mixed"
            " | LEDs wrong at the end | Last picture right after |"
        ),
        "| --- | --- | ---: | ---: | ---: | ---: |",
        *lines,
    ]


def compare(results: Sequence[Results], spread: float = faults.SPREAD) -> str:
    """Our versions next to each other, and how many times as fast the last one is."""
    versions = [one.folder.name for one in results]
    lines = []
    wrong = {
        case: f"{one.folder.name}: {reason}"
        for one in results
        for case, reason in one.faults(spread)
    }
    first = next(
        (each for one in results for case in all_cases() if (each := one.speeds(case))),
        None,
    )
    if first is None:
        raise SystemExit("Nothing to show")
    lines += [_computer(first[0]), ""]
    unsure = False
    for name, title in RELEASES.items():
        lines += [
            *(title, ""),
            _row("Protocol", "LEDs", *versions, "Times as fast"),
            _row("---", *("---:" for _ in range(len(versions) + 2))),
        ]
        for case in all_cases():
            medians = [one.medians(case).get(name) for one in results]
            times = [median for median in medians if median is not None]
            if case in wrong or len(times) < len(versions):
                continue
            named = PROTOCOLS[case.protocol].title
            if case.sender == OURS_SYNC:
                named += ", with sync packets"
            cells = [*map(_time, times), f"{times[0] / times[-1]:.2f}"]
            if name == "calls":
                for column, one in enumerate(results):
                    rounds = [each["seconds"] for each in one.calls(case)]
                    if faults.calls_differ(rounds, spread):
                        cells[column] = cells[-1] = "(1)"
                        unsure = True
            lines.append(_row(named, f"{case.leds:,}", *cells))
        lines.append("")
    if unsure:
        percent = f"{2 * spread * 100:g}"
        lines += [
            f"(1) The rounds differ by more than {percent} %, too much to give a number.",
            "",
        ]
    if wrong:
        lines += ["Left out:", ""]
        lines += [f"- {case.name}: {reason}" for case, reason in wrong.items()]
    return "\n".join(lines).rstrip() + "\n"


RELEASES = {
    "calls": "Microseconds for one call at 60 frames a second:",
    "offload": "Microseconds for a frame, one after the other, on a card that cuts:",
    "plain": "The same on a card that leaves the cutting to Linux:",
}
