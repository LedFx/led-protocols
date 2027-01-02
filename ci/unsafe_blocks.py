"""Lists every unsafe block and function in native/, and compares them with what was run.

    python ci/unsafe_blocks.py list
    python ci/unsafe_blocks.py compare TARGET=EXPORT.json [TARGET=EXPORT.json ...]

TARGET is the Rust target that a run was built for, as x86_64-unknown-linux-gnu, and
EXPORT.json what "llvm-cov export" says about it. Each block has to be reached by one of the
runs, or stand in ci/unsafe_exceptions.toml with the reason. An exception that matches
nothing, or that a run reached, is an error too.
"""

import argparse
import json
import re
import sys
import tomllib
from bisect import bisect_right
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path
from posixpath import normpath
from typing import NotRequired, TypedDict, cast

ROOT = Path(__file__).resolve().parents[1]
EXCEPTIONS = ROOT / "ci" / "unsafe_exceptions.toml"
# The fuzzer's own unsafe code is not the library's.
LEFT_OUT = ("native/target/", "native/fuzz/")

Position = tuple[int, int]
Code = tuple[Position, Position]


class Exception_(TypedDict):
    file: str
    # Without one it is about the whole file.
    item: NotRequired[str]
    reason: str


class ExportedFile(TypedDict):
    filename: str
    # Line, column, count, whether it has a count, and two more that nothing here needs.
    segments: list[tuple[int, int, int, bool, bool, bool]]


@dataclass(frozen=True)
class Unsafe:
    """One unsafe block, function or impl."""

    file: str
    line: int
    kind: str
    # The function around a block, or what the item is called.
    item: str
    # From where to where its code goes, in an impl from its first function on. None if it
    # has none.
    code: Code | None
    # The #[cfg(...)] around it.
    conditions: tuple[str, ...]

    def __str__(self) -> str:
        return f"{self.file}:{self.line} {self.kind} in {self.item}"


_NO_CODE = re.compile(
    r"""//[^\n]*
      | /\*
      | b?r(?P<hashes>\#*)"
      | b?c?"(?:\\.|[^"\\])*"
      | b?'(?:\\(?:x[0-9a-fA-F]{2}|u\{[^}]*\}|.)|[^'\\])'
    """,
    re.VERBOSE | re.DOTALL,
)


def code_only(source: str) -> str:
    """The source with spaces for comments and for what is in quotes. Lines stay."""
    out: list[str] = []
    at = 0
    while match := _NO_CODE.search(source, at):
        end = match.end()
        if match[0] == "/*":
            depth = 1
            while depth and end < len(source):
                if source.startswith("/*", end):
                    depth, end = depth + 1, end + 2
                elif source.startswith("*/", end):
                    depth, end = depth - 1, end + 2
                else:
                    end += 1
        elif match["hashes"] is not None:
            close = source.find('"' + match["hashes"], end)
            end = len(source) if close < 0 else close + 1 + len(match["hashes"])
        out.append(source[at : match.start()])
        out.append(re.sub(r"[^\n]", " ", source[match.start() : end]))
        at = end
    return "".join(out) + source[at:]


def _closing(code: str, opening: int) -> int:
    """Where the bracket at this place is closed."""
    pairs, depth = {"(": ")", "[": "]", "{": "}"}, 0
    for at in range(opening, len(code)):
        if code[at] in pairs:
            depth += 1
        elif code[at] in pairs.values():
            depth -= 1
            if depth == 0:
                return at
    return len(code)


def _item_end(code: str, at: int) -> int:
    """The end of the item, statement or field that starts here."""
    while at < len(code):
        letter = code[at]
        if letter in ";,":
            return at
        if letter in "([":
            at = _closing(code, at)
        elif letter == "{":
            at = _closing(code, at)
            otherwise = re.compile(r"\s*else\b").match(code, at + 1)
            if otherwise is None:
                return at
            at = otherwise.end() - 1
        elif letter in ")]}":
            return at
        at += 1
    return at


def _conditions(source: str, code: str) -> list[tuple[int, int, str]]:
    """What each #[cfg(...)] holds for: from, to, and the condition."""
    found = []
    for match in re.finditer(r"#\s*(!?)\s*\[\s*cfg\s*\(", code):
        end = _closing(code, match.end() - 1)
        condition = source[match.end() : end]
        at = _closing(code, code.index("[", match.start())) + 1
        if match[1]:
            found.append((0, len(code), condition))
            continue
        while attribute := re.compile(r"\s*#\s*\[").match(code, at):
            at = _closing(code, attribute.end() - 1) + 1
        found.append((at, _item_end(code, at), condition))
    return found


def _functions(code: str) -> list[tuple[int, int, str]]:
    found = []
    for match in re.finditer(r"\bfn\s+(\w+)", code):
        end = _item_end(code, match.end())
        found.append((match.start(), end, match[1]))
    return found


def unsafe_in(source: str, file: str) -> Iterator[Unsafe]:
    code = code_only(source)
    conditions, functions = _conditions(source, code), _functions(code)
    lines = [0, *(match.end() for match in re.finditer("\n", code))]

    def position(at: int) -> Position:
        line = bisect_right(lines, at)
        return line, at - lines[line - 1] + 1

    for match in re.finditer(r"\bunsafe\b\s*", code):
        rest = code[match.end() :]
        around = [name for start, end, name in functions if start < match.start() < end]
        item = around[-1] if around else "the file"
        starts, opening = 0, match.end()
        if rest.startswith("{"):
            kind, starts = "block", match.end() + 1
            starts += len(code[starts:]) - len(code[starts:].lstrip())
        elif function := re.match(r"(?:extern\s+)?fn\s+(\w+)", rest):
            kind, item = "function", function[1]
            end = match.end() + function.end()
            body = code.find("{", end)
            declared = code.find(";", end)
            if body < 0 or 0 <= declared < body and "[" not in code[end:declared]:
                continue  # only declared
            starts, opening = match.start(), body
        elif implementation := re.match(r"impl\b(.*?)\{", rest, re.DOTALL):
            kind, item = "impl", " ".join(implementation[1].split())
            opening = match.end() + implementation.end() - 1
            inner = re.compile(r"\bfn\b").search(code, opening, _closing(code, opening))
            starts = inner.start() if inner else 0
        else:
            # The type of a function, an attribute, or a block of extern declarations.
            continue
        ends = position(_closing(code, opening))
        yield Unsafe(
            file,
            position(match.start())[0],
            kind,
            item,
            (position(starts), ends) if starts else None,
            tuple(
                text for start, end, text in conditions if start <= match.start() < end
            ),
        )


def unsafe_in_library(root: Path = ROOT) -> list[Unsafe]:
    found: list[Unsafe] = []
    for path in sorted((root / "native").rglob("*.rs")):
        file = path.relative_to(root).as_posix()
        if not file.startswith(LEFT_OUT):
            found += unsafe_in(path.read_text(encoding="utf-8"), file)
    return found


def holds(condition: str, target: str) -> bool:
    """Whether a build for this target has what is under this #[cfg(...)]."""
    condition = condition.strip().rstrip(",")
    if match := re.fullmatch(r"(all|any|not)\s*\((.*)\)", condition, re.DOTALL):
        parts: list[str] = []
        depth, start, inner = 0, 0, match[2]
        for at, letter in enumerate(inner):
            depth += (letter == "(") - (letter == ")")
            if letter == "," and depth == 0:
                parts.append(inner[start:at])
                start = at + 1
        parts.append(inner[start:])
        values = [holds(part, target) for part in parts if part.strip()]
        if match[1] == "not":
            return not values[0]
        return all(values) if match[1] == "all" else any(values)
    arch, _, system = target.partition("-")
    windows = "windows" in system
    names = {
        "linux": "linux" in system,
        "windows": windows,
        "macos": "darwin" in system,
    }
    if match := re.fullmatch(r'(\w+)\s*=\s*"([^"]*)"', condition):
        name, value = match[1], match[2]
        if name == "target_arch":
            return value == ("arm" if arch.startswith("armv") else arch)
        if name == "target_os":
            return names.get(value, False)
        if name == "target_endian":
            return value == "little"
        if name == "target_pointer_width":
            return value == ("32" if arch.startswith(("arm", "i")) else "64")
        raise ValueError(f"unknown condition {condition}")
    if condition in ("unix", "windows"):
        return windows == (condition == "windows")
    if condition == "miri":
        return False  # it has no coverage
    # What a run may have or not: its coverage doesn't name the code if not.
    if condition in ("test", "fuzzing", "Py_GIL_DISABLED", "debug_assertions"):
        return True
    raise ValueError(f"unknown condition {condition}")


def ran(segments: list[tuple[int, int, int, bool, bool, bool]], code: Code) -> bool:
    """Whether the code from here to there ran. Where it starts can be a place without a
    count, as that of "let" is, so a count further on is as good."""
    starts, ends = code
    index = bisect_right([(s[0], s[1]) for s in segments], starts)
    for line, column, count, counted, *_ in segments[max(index - 1, 0) :]:
        if (line, column) >= ends:
            break
        if counted and count:
            return True
    return False


def reached(
    blocks: list[Unsafe], runs: list[tuple[str, Path]], root: Path = ROOT
) -> set[Unsafe]:
    found: set[Unsafe] = set()
    for target, path in runs:
        export = cast(
            dict[str, list[dict[str, list[ExportedFile]]]],
            json.loads(path.read_text(encoding="utf-8")),
        )
        files: dict[str, list[ExportedFile]] = {}
        for data in export["data"]:
            for file in data["files"]:
                # A path can go by way of others: native/fuzz/python/../../src/lib.rs.
                name = normpath(file["filename"].replace("\\", "/"))
                name = name[name.rfind("/native/") + 1 :]
                files.setdefault(name, []).append(file)
        for block in blocks:
            code = block.code
            if code is None or not all(holds(c, target) for c in block.conditions):
                continue
            if any(ran(f["segments"], code) for f in files.get(block.file, [])):
                found.add(block)
    return found


def problems(
    blocks: list[Unsafe], found: set[Unsafe], exceptions: list[Exception_]
) -> list[str]:
    wrong = []
    excepted: set[Unsafe] = set()
    for exception in exceptions:
        item = exception.get("item")
        name = f"{exception['file']}: {item}" if item else exception["file"]
        if not exception["reason"].strip():
            wrong.append(f"{name} is an exception without a reason")
        matching = {
            block
            for block in blocks
            if block.file == exception["file"] and item in (None, block.item)
        }
        if not matching:
            wrong.append(f"{name} is an exception, but there is no such unsafe code")
        elif matching <= found:
            wrong.append(f"{name} is an exception, but was reached: take it out")
        excepted |= matching
    wrong += [
        f"{block} was reached by no run"
        for block in blocks
        if block not in found and block not in excepted
    ]
    return wrong


def _run(argument: str) -> tuple[str, Path]:
    target, separator, path = argument.partition("=")
    if not separator:
        raise argparse.ArgumentTypeError("expected TARGET=EXPORT.json")
    return target, Path(path)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("list")
    commands.add_parser("compare").add_argument("runs", nargs="+", type=_run)
    arguments = parser.parse_args()
    blocks = unsafe_in_library()
    if arguments.command == "list":
        for block in blocks:
            print(block)
        print(f"{len(blocks)} in all", file=sys.stderr)
        return 0
    found = reached(blocks, cast(list[tuple[str, Path]], arguments.runs))
    table = tomllib.loads(EXCEPTIONS.read_text(encoding="utf-8"))
    wrong = problems(blocks, found, cast(list[Exception_], table.get("exception", [])))
    for problem in wrong:
        print(problem)
    print(f"{len(found)} of {len(blocks)} unsafe blocks and functions reached")
    return 1 if wrong else 0


if __name__ == "__main__":
    sys.exit(main())
