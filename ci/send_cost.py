"""How much work a send is for the processor, before and after a change.

    python ci/send_cost.py BASE [HEAD]

Builds both commits, without HEAD the files as they are. Counts the instructions of the calls
in send_cost_cases.py with Valgrind's callgrind, and prints a table in Markdown. The count
doesn't depend on how busy the computer is. "Benchmarks" in CONTRIBUTING.md has what it
doesn't say.
"""

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import TypedDict

ROOT = Path(__file__).resolve().parents[1]
CASES = Path(__file__).with_name("send_cost_cases.py")
# What is marked: more than twice the largest difference that was measured without a change
# in the code of a case, 0.4 %. See CONTRIBUTING.md.
LIMIT = 0.01


class Report(TypedDict):
    rounds: int
    sends: int
    cases: dict[str, str | None]


@dataclass(frozen=True)
class Count:
    """Instructions of one send, or why there are none."""

    instructions: float | None
    wrong: str = ""


def _run(*command: str | Path, folder: Path, **more: str) -> None:
    # What it prints is no part of the table.
    subprocess.run(
        command, check=True, cwd=folder, env={**os.environ, **more}, stdout=sys.stderr
    )


def _sources(commit: str | None, folder: Path) -> None:
    """Put the files of a commit there, or without one those that are here now."""
    folder.mkdir()
    if commit is None:
        listed = subprocess.run(
            ["git", "ls-files", "-z", "--cached", "--others", "--exclude-standard"],
            cwd=ROOT,
            check=True,
            capture_output=True,
            text=True,
        ).stdout
        for name in filter(None, listed.split("\0")):
            if (ROOT / name).is_file():
                (folder / name).parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(ROOT / name, folder / name)
        return
    archive = folder.with_suffix(".tar")
    _run("git", "archive", f"--output={archive}", commit, folder=ROOT)
    # With the time of now: by the times of a commit Cargo would think that nothing changed.
    _run("tar", "-xmf", archive, folder=folder)


def _build(commit: str | None, work: Path, package: Path) -> None:
    """Install a commit in a folder of its own.

    Both are built at the same path, as the path has a part in the order of the functions.
    """
    source, wheels = work / "source", work / "wheels"
    for folder in (source, wheels):
        shutil.rmtree(folder, ignore_errors=True)
    _sources(commit, source)
    target = str(work / "target")
    python = ("--python", sys.executable)
    build = ("uv", "build", "--wheel", *python, "--out-dir", str(wheels))
    _run(*build, folder=source, CARGO_TARGET_DIR=target)
    install = ("uv", "pip", "install", *python, "--no-deps", "--target", str(package))
    _run(*install, next(wheels.glob("*.whl")), folder=work)


def totals(profile: str) -> list[int]:
    """The instructions between one of callgrind's dumps and the next, in order."""
    return [
        int(total) for total in re.findall(r"^totals: (\d+)$", profile, re.MULTILINE)
    ]


def counts(profile: str, report: Report) -> dict[str, Count]:
    """Match the dumps with the cases.

    There is one dump at the start of each case and one after each round, and the last is at
    the end of the program. The smallest round counts: now and then one has something else
    in it, such as sACN's list of universes.
    """
    rounds, cases = report["rounds"], report["cases"]
    each = totals(profile)
    ran = [name for name, wrong in cases.items() if wrong is None]
    if len(each) != len(ran) * (rounds + 1) + 1:
        raise RuntimeError(f"{len(each)} dumps for {len(ran)} cases of {rounds} rounds")
    found = {name: Count(None, wrong or "") for name, wrong in cases.items()}
    for number, name in enumerate(ran):
        first = number * (rounds + 1) + 1
        found[name] = Count(min(each[first : first + rounds]) / report["sends"])
    return found


def _count(package: Path, work: Path) -> dict[str, Count]:
    profile, report = work / f"{package.name}.out", work / f"{package.name}.json"
    _run(
        *("setarch", "--addr-no-randomize", "valgrind", "--quiet", "--tool=callgrind"),
        *("--dump-before=getpgrp", "--combine-dumps=yes", "--compress-strings=no"),
        f"--callgrind-out-file={profile}",
        *(sys.executable, "-B", CASES, package, report),
        folder=work,
        PYTHONPATH=str(package),
        PYTHONHASHSEED="0",
    )
    return counts(profile.read_text(), json.loads(report.read_text()))


def table(base: dict[str, Count], head: dict[str, Count]) -> str:
    """The largest change first, and at the end what can't be compared."""
    changes: list[tuple[float, str]] = []
    others: list[str] = []
    for name, now in head.items():
        before = base.get(name, Count(None, "no such case"))
        if before.instructions is None or now.instructions is None:
            cells = [
                "-" if count.instructions is None else f"{count.instructions:,.0f}"
                for count in (before, now)
            ]
            others.append(f"| {name} | {cells[0]} | {cells[1]} | no comparison |")
            continue
        change = now.instructions / before.instructions - 1
        text = f"{change:+.1%}"
        if abs(change) > LIMIT:
            text = f"**{text}, {'more' if change > 0 else 'less'} work**"
        row = f"| {name} | {before.instructions:,.0f} | {now.instructions:,.0f} | {text} |"
        changes.append((change, row))
    changes.sort(key=lambda each: -abs(each[0]))
    more = sum(change > LIMIT for change, _ in changes)
    less = sum(change < -LIMIT for change, _ in changes)
    lines = [
        "### Instructions of a send, in our own code",
        "",
        f"Of {len(head)} cases {more} became more work and {less} less, by more than"
        f" {LIMIT:.0%}."
        + (f" {len(others)} can't be compared." if others else "")
        + " Without a change it is up to 0.4%. The system's share is not in it.",
        "",
        "| Case | Before | After | Change |",
        "| --- | ---: | ---: | ---: |",
        *(row for _, row in changes),
        *others,
    ]
    reasons: dict[str, list[str]] = {}
    for when, version in (("Before", base), ("After", head)):
        for name, count in version.items():
            if count.instructions is None:
                reasons.setdefault(f"{when}: {count.wrong}", []).append(name)
    if reasons:
        lines += ["", "No comparison:", ""]
        lines += [
            f"- {wrong}\n  ({'; '.join(names)})" for wrong, names in reasons.items()
        ]
    return "\n".join(lines) + "\n"


def main() -> None:
    parser = argparse.ArgumentParser(description=(__doc__ or "").split("\n", 1)[0])
    parser.add_argument("base", help="a commit, as origin/main")
    parser.add_argument("head", nargs="?", help="another; without it the files here")
    arguments = parser.parse_args()
    if shutil.which("valgrind") is None:
        raise SystemExit("It needs Valgrind: apt install valgrind")
    with tempfile.TemporaryDirectory() as folder:
        work = Path(folder)
        base, head = work / "before", work / "after"
        _build(arguments.base, work, base)
        _build(arguments.head, work, head)
        now = _count(head, work)
        print(table(_count(base, work), now))
    # An older version may not know a call. This one has to, or its case needs an update.
    if broken := [name for name, count in now.items() if count.instructions is None]:
        raise SystemExit(f"These can't run any more: {'; '.join(broken)}")


if __name__ == "__main__":
    main()
