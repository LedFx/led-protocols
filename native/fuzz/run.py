"""Runs the fuzz targets and the sanitizers. "Memory safety" in CONTRIBUTING.md has the use.

    python native/fuzz/run.py fuzz [--seconds N] [--checked] [TARGET or AREA ...]
    python native/fuzz/run.py coverage --output DIRECTORY [TARGET ...]
    python native/fuzz/run.py calls {random,threads,races} [--seconds N] [--sanitizer thread]
    python native/fuzz/run.py miri
    python native/fuzz/run.py tests {library,targets} [--output DIRECTORY] [--under EMULATOR]

The last line says how it went, and so does the exit code: 0 if nothing was found, 1 if
something was, and 2 if something did not run, as it could not be built or started.
"""

import argparse
import hashlib
import json
import os
import shlex
import shutil
import subprocess
import sys
import sysconfig
import tempfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import cast

FUZZ = Path(__file__).resolve().parent
NATIVE = FUZZ.parent
TOOLCHAIN = os.environ.get("FUZZ_TOOLCHAIN", "nightly")
CARGO = ["cargo", f"+{TOOLCHAIN}"]
TARGET = Path(os.environ.get("CARGO_TARGET_DIR", FUZZ / "target")).resolve()
# Cargo's arguments for the targets that need neither Python nor libFuzzer.
WITHOUT_PYTHON = ["--manifest-path", str(FUZZ / "Cargo.toml"), "--no-default-features"]
WITHOUT_PYTHON += ["--workspace", "--exclude", "led-protocols-python"]


def host() -> str:
    told = subprocess.run(
        ["rustc", f"+{TOOLCHAIN}", "-vV"], capture_output=True, text=True, check=True
    )
    return next(
        line.removeprefix("host: ")
        for line in told.stdout.splitlines()
        if line.startswith("host: ")
    )


def symbolizer() -> str:
    """What gives a sanitizer's report its functions and lines. Rust's tools don't have it.
    Windows has its own, and a path with a colon can't stand in the sanitizer's options."""
    if os.name == "nt":
        return ""
    versions = sorted(
        Path("/usr/lib").glob("llvm-*/bin/llvm-symbolizer"),
        key=lambda path: float(path.parts[3].removeprefix("llvm-")),
    )
    return shutil.which("llvm-symbolizer") or str(versions[-1] if versions else "")


def environment() -> dict[str, str]:
    """This Python for the targets that have one in them, with its NumPy."""
    env = dict(os.environ)
    # A Python that was moved still names the folder that it was built for.
    library = os.pathsep.join(
        [str(sysconfig.get_config_var("LIBDIR") or ""), f"{sys.base_prefix}/lib"]
    )
    symbols = f"external_symbolizer_path={path}:" if (path := symbolizer()) else ""
    env |= {
        "PYO3_PYTHON": sys.executable,
        "PYTHONHOME": sys.base_prefix,
        "FUZZ_SITE_PACKAGES": sysconfig.get_path("purelib"),
        "LD_LIBRARY_PATH": f"{library}:{env.get('LD_LIBRARY_PATH', '')}",
        "LIBRARY_PATH": f"{library}:{env.get('LIBRARY_PATH', '')}",
        "PATH": f"{sys.base_prefix}{os.pathsep}{env['PATH']}",
        # Python keeps some memory until the end, which is no leak of ours.
        "ASAN_OPTIONS": f"detect_leaks=0:{symbols}" + env.get("ASAN_OPTIONS", ""),
        # What Python and NumPy do among themselves would be told as races, since they are
        # built without the sanitizer.
        "TSAN_OPTIONS": f"halt_on_error=1:ignore_noninstrumented_modules=1:{symbols}"
        + env.get("TSAN_OPTIONS", ""),
    }
    if not sysconfig.get_config_var("Py_GIL_DISABLED"):
        # A bytes object in Python's own pool has no red zone around it.
        env["PYTHONMALLOC"] = "malloc"
    return env


def targets(chosen: list[str]) -> list[str]:
    everything = sorted(path.stem for path in (FUZZ / "fuzz_targets").glob("*.rs"))
    found: list[str] = []
    for name in chosen:
        some = [t for t in everything if t == name or t.startswith(f"{name}_")]
        if not some:
            raise SystemExit(f"no target {name}: {', '.join(everything)}")
        found += some
    return found or everything


@dataclass
class Report:
    """What did not go well, by name."""

    found: list[str] = field(default_factory=list)
    did_not_run: list[str] = field(default_factory=list)

    def run(
        self, *steps: list[str], name: str, repeat: str, looks: bool = True
    ) -> bool:
        """Runs the steps until one fails. Those before the last one build the program and
        start it without its work. Only the last one looks for something, if any does."""
        for number, step in enumerate(steps, 1):
            print(f"{name}: {shlex.join(step)}", flush=True)
            code = subprocess.run(
                step, check=False, cwd=NATIVE, env=environment()
            ).returncode
            if code and not (looks and number == len(steps)):
                self.did_not_run.append(name)
                print(f"::error::{name} did not run (exit code {code}), see above.")
                return False
            if code:
                self.found.append(name)
                print(
                    f"::error::{name} found something (exit code {code}), see above."
                    f" To repeat it: {repeat}"
                )
                return False
        return True

    def end(self) -> int:
        """Says it in one line, and gives the exit code."""
        parts = []
        if self.found:
            parts.append(f"FOUND SOMETHING: {', '.join(self.found)}.")
        if self.did_not_run:
            parts.append(f"DID NOT RUN: {', '.join(self.did_not_run)}.")
        print(" ".join(parts) or "All of it ran and found nothing.", flush=True)
        return 1 if self.found else 2 if self.did_not_run else 0


def corpus(target: str) -> str:
    """Where new inputs go. What the repository has is put in: a line of hex digits for each."""
    grown = FUZZ / "corpus" / target
    grown.mkdir(parents=True, exist_ok=True)
    for line in (FUZZ / "seeds" / f"{target}.txt").read_text().split():
        seed = bytes.fromhex(line)
        (grown / hashlib.sha1(seed, usedforsecurity=False).hexdigest()).write_bytes(
            seed
        )
    return str(grown)


def fuzz(report: Report, chosen: list[str], seconds: int, checked: bool) -> None:
    for target in targets(chosen):
        command = [*CARGO, "fuzz", "run", "--fuzz-dir", str(FUZZ)]
        # As users have it. With the checks of a debug build, an overflow or a broken rule of
        # the standard library ends the program, before it can do what it does in a release.
        command += [target] if checked else ["--release", target]
        start = [*command, "--", "-help=1"]
        command += [corpus(target), "--", f"-max_total_time={seconds}", "-timeout=60"]
        # Long inputs from the start, not only once the short ones give nothing new.
        longest = 4096 if target.startswith("kernels") else 512
        command += ["-len_control=0", f"-max_len={longest}", "-print_final_stats=1"]
        # Python and the sanitizer keep more of what was freed the longer it runs.
        command += ["-rss_limit_mb=6000"]
        repeat = (
            f"python native/fuzz/run.py fuzz {target} --seconds {max(seconds, 600)}"
            + " --checked" * checked
        )
        name = f"{target} (checked)" if checked else target
        report.run(start, command, name=name, repeat=repeat)


def tool(name: str) -> str:
    """One of LLVM's tools that come with the toolchain."""
    root = subprocess.run(
        ["rustc", f"+{TOOLCHAIN}", "--print", "sysroot"],
        capture_output=True,
        text=True,
        check=True,
    ).stdout.strip()
    suffix = ".exe" if os.name == "nt" else ""
    found = Path(root, "lib", "rustlib", host(), "bin", name + suffix)
    if not found.exists():
        raise SystemExit("rustup component add llvm-tools is missing")
    return str(found)


def export(profile: Path, programs: list[Path], output: Path) -> None:
    objects = [str(programs[0])]
    for program in programs[1:]:
        objects += ["-object", str(program)]
    with output.open("wb") as file:
        subprocess.run(
            [
                tool("llvm-cov"),
                "export",
                "-skip-expansions",
                "-skip-functions",
                # Only the library's files, not those of the crates and of Rust.
                "-ignore-filename-regex=[/\\\\](registry|rustc|rustlib)[/\\\\]",
                "-instr-profile",
                str(profile),
                *objects,
            ],
            stdout=file,
            check=True,
        )


def coverage(report: Report, chosen: list[str], output: Path) -> None:
    """What the inputs that fuzz() collected reach, for ci/unsafe_blocks.py."""
    output.mkdir(parents=True, exist_ok=True)
    for target in targets(chosen):
        command = [*CARGO, "fuzz", "coverage", "--fuzz-dir", str(FUZZ)]
        command += ["--target-dir", str(TARGET / "coverage"), target]
        command.append(corpus(target))
        repeat = f"python native/fuzz/run.py coverage {target} --output DIRECTORY"
        # It runs only inputs that found nothing. So a failure is one of the tools.
        name = f"the coverage of {target}"
        if not report.run(command, name=name, repeat=repeat, looks=False):
            continue
        built = TARGET / "coverage" / host() / "release" / target
        profile = FUZZ / "coverage" / target / "coverage.profdata"
        export(profile, [built], output / f"{target}.json")


def calls(report: Report, what: str, seconds: int, sanitizer: str) -> None:
    """python/calls.py in a Python with the sanitizer, without libFuzzer."""
    manifest = FUZZ / "python" / "Cargo.toml"
    command = [*CARGO, "run", "--release", "--manifest-path", str(manifest)]
    command += ["--bin", "python", "--target", host()]
    if sanitizer == "thread":
        command.append("-Zbuild-std")
    os.environ["RUSTFLAGS"] = f"-Zsanitizer={sanitizer} --cfg fuzzing"
    repeat = f"python native/fuzz/run.py calls {what} --sanitizer {sanitizer}"
    report.run(
        [*command, "--", "random", "0"],
        [*command, "--", what, str(seconds)],
        name=f"calls {what} ({sanitizer})",
        repeat=f"{repeat} --seconds {seconds}",
    )


def tests(
    report: Report,
    of: str,
    only: list[str],
    output: Path | None,
    target: str,
    sanitizer: str,
    under: str,
) -> None:
    """The library's own tests, or those of the fuzz crate, which run its targets over made-up
    inputs without Python and libFuzzer. And what they reach."""
    command = [*CARGO, "test", "--locked", "--target", target]
    if of == "library":
        command += ["--lib", "--bins"]
    else:
        command += ["--release", *WITHOUT_PYTHON]
    flags = ["-Cinstrument-coverage"] if output else []
    if sanitizer == "address":
        flags.append("-Zsanitizer=address")
        if of == "library" and target == "aarch64-unknown-linux-gnu":
            # The library leaves Python's functions open, as Python has them when it loads it.
            # The tests call none. But with a sanitizer GNU's linker, which Rust uses there,
            # wants them all the same.
            version = sysconfig.get_config_var("LDVERSION")
            flags.append(f"-Clink-arg=-lpython{version}")
    os.environ["RUSTFLAGS"] = " ".join(flags)
    if under:
        # Cargo starts each test with it: an emulator of another processor.
        os.environ[f"CARGO_TARGET_{target.upper().replace('-', '_')}_RUNNER"] = under
    with tempfile.TemporaryDirectory() as folder:
        os.environ["LLVM_PROFILE_FILE"] = str(Path(folder, "%p-%m.profraw"))
        repeat = f"python native/fuzz/run.py tests {of}"
        repeat += f" --target {target} --sanitizer {sanitizer}"
        if under:
            repeat += f" --under {shlex.quote(under)}"
        if only:
            repeat += f" --only {' '.join(only)}"
        good = report.run(
            [*command, "--", "--list"],
            [*command, "--", "--test-threads=1", *only],
            name=f"tests of the {of}",
            repeat=repeat,
        )
        if not good or output is None:
            return
        output.mkdir(parents=True, exist_ok=True)
        told = subprocess.run(
            [*command, "--no-run", "--message-format=json"],
            cwd=NATIVE,
            env=environment(),
            capture_output=True,
            text=True,
            check=True,
        )
        messages = [
            cast(dict[str, object], json.loads(line))
            for line in told.stdout.splitlines()
            if line.startswith("{")
        ]
        programs = [Path(str(m["executable"])) for m in messages if m.get("executable")]
        profile = Path(folder, "all.profdata")
        raw = [str(path) for path in Path(folder).glob("*.profraw")]
        merge = [tool("llvm-profdata"), "merge", "-sparse", *raw, "-o", str(profile)]
        subprocess.run(merge, check=True)
        export(profile, programs, output / f"tests-{of}.json")


def miri(report: Report) -> None:
    """The targets that need no Python, over made-up inputs, by the rules of Rust itself. Not
    the library's tests, but for one: they try every length, which takes Miri hours."""
    test = [*CARGO, "miri", "test", "--locked"]
    kernels = [*test, *WITHOUT_PYTHON[:3], "--bins"]
    # Miri's processor has only what the program is built for.
    runs = {
        "kernels": ("", kernels, "made_up_inputs"),
        "kernels with AVX2": (
            "-Ctarget-feature=+ssse3,+avx2",
            kernels,
            "made_up_inputs",
        ),
        "transport": (
            "",
            [
                *test,
                *WITHOUT_PYTHON[:3],
                "-p",
                "transport-programs",
                "--test",
                "programs",
            ],
            "",
        ),
        "a batch": ("", [*test, "--lib"], "the_kernel_can_follow"),
    }
    os.environ["MIRIFLAGS"] = "-Zmiri-disable-isolation"
    for name, (flags, command, only) in runs.items():
        os.environ["RUSTFLAGS"] = flags
        report.run(
            [*command, "--", "--list"],
            [*command, "--", *only.split()],
            name=f"Miri, {name}",
            repeat="python native/fuzz/run.py miri",
        )


def main() -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    commands = parser.add_subparsers(dest="command", required=True)
    of = {
        name: commands.add_parser(name)
        for name in ("fuzz", "coverage", "calls", "tests", "miri")
    }
    for name, command in of.items():
        if name in ("fuzz", "calls"):
            command.add_argument("--seconds", type=int, default=60)
        elif name != "miri":
            # What it reached. Not every Rust target can tell.
            command.add_argument("--output", type=Path, required=name == "coverage")
        if name in ("fuzz", "coverage"):
            command.add_argument("targets", nargs="*")
    of["fuzz"].add_argument("--checked", action="store_true")
    of["calls"].add_argument("what", choices=("random", "threads", "races"))
    of["tests"].add_argument("of", choices=("library", "targets"))
    of["tests"].add_argument("--target", default="")
    of["tests"].add_argument("--under", default="")
    of["tests"].add_argument("--only", nargs="*", default=[])
    for name, others in (("calls", "thread"), ("tests", "none")):
        of[name].add_argument(
            "--sanitizer", choices=("address", others), default="address"
        )
    given = parser.parse_args()
    if shutil.which("cargo") is None:
        raise SystemExit("cargo is missing")
    report = Report()
    if given.command == "fuzz":
        fuzz(
            report,
            cast(list[str], given.targets),
            cast(int, given.seconds),
            cast(bool, given.checked),
        )
    elif given.command == "coverage":
        output = cast(Path, given.output).resolve()
        coverage(report, cast(list[str], given.targets), output)
    elif given.command == "calls":
        what, sanitizer = cast(str, given.what), cast(str, given.sanitizer)
        calls(report, what, cast(int, given.seconds), sanitizer)
    elif given.command == "miri":
        miri(report)
    else:
        tests(
            report,
            cast(str, given.of),
            cast(list[str], given.only),
            given.output and cast(Path, given.output).resolve(),
            cast(str, given.target) or host(),
            cast(str, given.sanitizer),
            cast(str, given.under),
        )
    return report.end()


if __name__ == "__main__":
    sys.exit(main())
