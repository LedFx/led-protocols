"""The folder of results: a file for each round of a case, written when it is done.

So a fault costs no more than one case, tables can be made again at any time, and a case
that is measured again replaces its old files.
"""

import json
import statistics
import sys
from collections.abc import Container, Iterator
from pathlib import Path

import pyperf

from benchmark import faults
from benchmark.calls import Calls
from benchmark.cases import ALL_OURS, PARTS, Case, Kind, Part, all_cases
from benchmark.steady import Steady

Suites = list[pyperf.BenchmarkSuite]


class Results:
    def __init__(self, folder: Path) -> None:
        self.folder = folder
        self._speed = folder / "speed"
        self._steady = folder / "steady"
        self._calls = folder / "calls"
        for part in (self._speed, self._steady, self._calls):
            part.mkdir(parents=True, exist_ok=True)

    @staticmethod
    def _name(case: Case) -> str:
        return case.name.replace("/", "_")

    def forget(self, case: Case, parts: Container[Part]) -> None:
        """Before these parts are measured again. The reason of a failure goes too."""
        name = self._name(case)
        (self._speed / f"{name}.error").unlink(missing_ok=True)
        for part in PARTS:
            if part in parts:
                for file in (self.folder / part).glob(f"{name}.*"):
                    file.unlink()

    def fail(self, case: Case, reason: str) -> None:
        """Note why there is no result."""
        print(f"Without {case.name}: {reason}", file=sys.stderr, flush=True)
        (self._speed / f"{self._name(case)}.error").write_text(reason)

    def failure(self, case: Case) -> str | None:
        file = self._speed / f"{self._name(case)}.error"
        return file.read_text() if file.exists() else None

    def speed_file(self, case: Case, number: int) -> Path:
        return self._speed / f"{self._name(case)}.{number}.json"

    def speeds(self, case: Case) -> Suites:
        """The rounds of a case."""
        files = sorted(self._speed.glob(f"{self._name(case)}.*.json"))
        return [pyperf.BenchmarkSuite.load(str(file)) for file in files]

    def save_steady(self, steady: Steady, number: int) -> None:
        name = self._name(Case.parse(steady["case"]))
        file = self._steady / f"{name}.{steady['network']}.{number}.json"
        file.write_text(json.dumps(steady, indent=1))

    def steady(self, case: Case) -> list[Steady]:
        files = sorted(self._steady.glob(f"{self._name(case)}.*.json"))
        return [json.loads(file.read_text()) for file in files]

    def save_calls(self, calls: Calls, number: int) -> None:
        name = self._name(Case.parse(calls["case"]))
        (self._calls / f"{name}.{number}.json").write_text(json.dumps(calls))

    def calls(self, case: Case) -> list[Calls]:
        files = sorted(self._calls.glob(f"{self._name(case)}.*.json"))
        return [json.loads(file.read_text()) for file in files]

    def medians(self, case: Case) -> dict[str, float]:
        """The time of a frame: by kind, and "calls" for single calls."""
        speeds = summary(self.speeds(case)).rounds if self.speeds(case) else {}
        found: dict[str, float] = {
            kind: statistics.median(rounds) for kind, rounds in speeds.items()
        }
        if calls := self.calls(case):
            seconds = [second for one in calls for second in one["seconds"]]
            found["calls"] = statistics.median(seconds)
        return found

    def unlike(self, earlier: "Results", times: float) -> list[str]:
        """What others need now and in earlier results, where that differs too much."""
        found = []
        for case in all_cases():
            if case.sender in ALL_OURS:
                continue
            before = earlier.medians(case)
            for name, now in self.medians(case).items():
                # Making alone is so short that a little more is many times as much.
                if name in before and name != "make":
                    factor = now / before[name]
                    if not 1 / times <= factor <= times:
                        found.append(
                            f"{case.name}: {factor:.2f} times the earlier time ({name})"
                        )
        return found

    def faults(self, spread: float = faults.SPREAD) -> Iterator[tuple[Case, str]]:
        """Each case that no table may show, and why."""
        for case in all_cases():
            if reason := self.failure(case):
                yield case, reason
            if rounds := self.speeds(case):
                for fault in faults.of_speed(summary(rounds), spread):
                    yield case, fault
            for one in self.steady(case):
                if one["network"] != "none":
                    continue
                wrong = faults.of_steady(one["sent"], one["arrived"], one["failed"])
                for fault in wrong:
                    yield case, fault
            for each in self.calls(case):
                wrong = faults.of_calls(
                    each["expected"], each["given"], each["failed"], each["reconnected"]
                )
                for fault in wrong:
                    yield case, fault


def values(rounds: Suites, kind: Kind) -> list[list[float]]:
    """The values of a kind in each round. Empty if the case hasn't this kind."""
    return [
        list(bench.get_values())
        for suite in rounds
        for bench in suite.get_benchmarks()
        if bench.get_name().endswith(f"/{kind}")
    ]


def summary(rounds: Suites) -> faults.Speed:
    benches = [bench for suite in rounds for bench in suite.get_benchmarks()]
    found = [bench.get_metadata() for bench in benches]
    kinds: tuple[Kind, ...] = ("make", "offload", "plain", "stream")
    cards = [each for each in found if "packets_given" in each]
    return faults.Speed(
        rounds={
            kind: [statistics.median(one) for one in each]
            for kind in kinds
            if (each := values(rounds, kind))
        },
        expected=sum(int(each["packets_expected"]) for each in cards) or None,
        given=sum(int(each["packets_given"]) for each in cards) or None,
        failed=sum(int(each["failed"]) for each in found),
        reconnected=sum(int(each["reconnected"]) for each in found),
    )
