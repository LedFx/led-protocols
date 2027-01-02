"""The list of unsafe code and its comparison with a run find what they are for."""

import json
import tomllib
from pathlib import Path
from typing import cast

import pytest

from ci.unsafe_blocks import (
    EXCEPTIONS,
    ROOT,
    Exception_,
    Unsafe,
    holds,
    problems,
    reached,
    unsafe_in,
    unsafe_in_library,
)

LINUX, ARM = "x86_64-unknown-linux-gnu", "aarch64-unknown-linux-gnu"

SOURCE = """\
// unsafe { in_a_comment() } /*
/* unsafe { /* nested */ unsafe {} } */
const TEXT: &str = "unsafe { \\" }";
const RAW: &str = r#"unsafe { " }"#;
const QUOTE: char = '"';
type Kernel = unsafe fn(&[u8]);
fn add<'a>(data: &'a [u8]) {
    #[cfg(target_arch = "x86_64")]
    if wide() {
        return unsafe { wide_add(data) };
    } else {
        unsafe { narrow_add(data) };
    }
    unsafe { plain_add(data) }
}
#[cfg(all(target_arch = "aarch64", target_os = "linux"))]
#[inline]
unsafe fn neon(data: &[u8; 4]) {
    work(data)
}
unsafe impl Send for Storage {}
unsafe impl GlobalAlloc for Counting {
    unsafe fn alloc(&self) -> *mut u8 { null() }
}
unsafe extern "C" {
    fn declared();
}
#[unsafe(no_mangle)]
fn last() {}
"""


def found() -> list[Unsafe]:
    return list(unsafe_in(SOURCE, "native/src/a.rs"))


def test_it_finds_the_code_and_not_the_words() -> None:
    x86 = ('target_arch = "x86_64"',)
    arm = ('all(target_arch = "aarch64", target_os = "linux")',)
    assert [(u.line, u.kind, u.item, u.conditions) for u in found()] == [
        (10, "block", "add", x86),
        (12, "block", "add", x86),
        (14, "block", "add", ()),
        (18, "function", "neon", arm),
        (21, "impl", "Send for Storage", ()),
        (22, "impl", "GlobalAlloc for Counting", ()),
        (23, "function", "alloc", ()),
    ]


@pytest.mark.parametrize(
    ("condition", "target", "expected"),
    [
        ('target_arch = "x86_64"', LINUX, True),
        ('target_arch = "x86_64"', ARM, False),
        ('target_arch = "arm"', "armv7-unknown-linux-gnueabihf", True),
        ('any(target_os = "linux", windows)', "x86_64-pc-windows-msvc", True),
        ('all(target_arch = "aarch64", not(target_os = "linux"))', ARM, False),
        ("all(unix, test,)", "aarch64-apple-darwin", True),
        ('all(target_os = "linux", not(all(test, miri)))', LINUX, True),
    ],
)
def test_conditions(condition: str, target: str, expected: bool) -> None:
    assert holds(condition, target) is expected


def test_a_condition_that_it_does_not_know_is_an_error() -> None:
    with pytest.raises(ValueError, match="unknown"):
        holds('feature = "new"', LINUX)


def export(path: Path, segments: list[tuple[int, int, int]]) -> Path:
    name = "/work/native/fuzz/python/../../src/a.rs"
    rows = [(*segment, True, True, False) for segment in segments]
    path.write_text(
        json.dumps({"data": [{"files": [{"filename": name, "segments": rows}]}]})
    )
    return path


def test_a_block_counts_only_where_it_was_built_and_ran(tmp_path: Path) -> None:
    # The function ran, and in it the else, but not the block in the if.
    counts = [(7, 1, 5), (9, 15, 0), (11, 6, 5), (18, 1, 0), (23, 39, 2)]
    run = export(tmp_path / "x86.json", counts)
    lines = {u.line for u in reached(found(), [(LINUX, run)])}
    assert lines == {12, 14, 22, 23}
    # On ARM the same counts are not those of code for x86-64.
    lines = {u.line for u in reached(found(), [(ARM, run)])}
    assert lines == {14, 22, 23}


def test_what_no_run_reached_needs_an_exception_with_a_reason() -> None:
    blocks = found()
    ran = {u for u in blocks if u.item in ("add", "alloc", "GlobalAlloc for Counting")}
    file = "native/src/a.rs"
    neon: Exception_ = {"file": file, "item": "neon", "reason": "No such computer."}
    send: Exception_ = {"file": file, "item": "Send for Storage", "reason": "No code."}
    assert problems(blocks, ran, [neon, send]) == []
    assert problems(blocks, ran, [send]) == [
        "native/src/a.rs:18 function in neon was reached by no run"
    ]
    whole: Exception_ = {"file": file, "reason": "Nobody runs it."}
    assert problems(blocks, ran, [whole]) == []
    assert "take it out" in problems(blocks, set(blocks), [whole])[0]
    vague: Exception_ = {**neon, "reason": " "}
    assert "without a reason" in problems(blocks, ran, [vague, send])[0]
    gone: Exception_ = {"file": file, "item": "gone", "reason": "Was there once."}
    assert "no such" in problems(blocks, ran, [neon, send, gone])[0]
    assert "take it out" in problems(blocks, set(blocks), [neon])[0]


def test_every_exception_of_the_library_is_about_code_that_is_there() -> None:
    table = tomllib.loads(EXCEPTIONS.read_text(encoding="utf-8"))
    exceptions = cast(list[Exception_], table["exception"])
    blocks = unsafe_in_library()
    excepted = {(e["file"], e.get("item")) for e in exceptions}
    everything_else = {
        b for b in blocks if not excepted & {(b.file, b.item), (b.file, None)}
    }
    assert problems(blocks, everything_else, exceptions) == []


def test_the_fuzz_targets_are_built_with_the_dependencies_of_the_library() -> None:
    def manifest(path: str) -> dict[str, object]:
        return tomllib.loads((ROOT / path).read_text(encoding="utf-8"))

    library = manifest("native/Cargo.toml")
    fuzz = manifest("native/fuzz/python/Cargo.toml")
    wanted = cast(dict[str, object], library["dependencies"])
    wanted["pyo3"] = cast(dict[str, object], wanted["pyo3"])["version"]
    used = cast(dict[str, object], fuzz["dependencies"])
    assert {name: used.get(name) for name in wanted} == wanted
    assert fuzz["build-dependencies"] == library["build-dependencies"]
    assert fuzz["target"] == library["target"]
