"""Runs the fuzz targets and the sanitizers. "Memory safety" in CONTRIBUTING.md has the use.

    python native/fuzz/run.py fuzz [--seconds N] [--checked] [TARGET or AREA ...]
    python native/fuzz/run.py coverage --output DIRECTORY [TARGET ...]
    python native/fuzz/run.py calls {random,threads,races} [--seconds N] [--sanitizer thread]
    python native/fuzz/run.py miri
    python native/fuzz/run.py tests {library,targets} [--output DIRECTORY] [--under EMULATOR]

With --quiet a run that finds something says only which one it was and how to repeat it:
the input and the trace could show a fault to everybody before it is mended.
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


def environment() -> dict[str, str]:
    """This Python for the targets that have one in them, with its NumPy."""
    env = dict(os.environ)
    # A Python that was moved still names the folder that it was built for.
    library = os.pathsep.join(
        [str(sysconfig.get_config_var("LIBDIR") or ""), f"{sys.base_prefix}/lib"]
    )
    env |= {
        "PYO3_PYTHON": sys.executable,
        "PYTHONHOME": sys.base_prefix,
        "FUZZ_SITE_PACKAGES": sysconfig.get_path("purelib"),
        "LD_LIBRARY_PATH": f"{library}:{env.get('LD_LIBRARY_PATH', '')}",
        "LIBRARY_PATH": f"{library}:{env.get('LIBRARY_PATH', '')}",
        "PATH": f"{sys.base_prefix}{os.pathsep}{env['PATH']}",
        # Python keeps some memory until the end, which is no leak of ours.
        "ASAN_OPTIONS": "detect_leaks=0:" + env.get("ASAN_OPTIONS", ""),
        # What Python and NumPy do among themselves would be told as races, since they are
        # built without the sanitizer.
        "TSAN_OPTIONS": "halt_on_error=1:ignore_noninstrumented_modules=1:"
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


def run(command: list[str], *, quiet: bool, name: str, repeat: str, cwd: Path) -> bool:
    """Runs a command. With quiet its output stays here, and is gone afterwards."""
    print(f"{name}: {shlex.join(command)}", flush=True)
    if not quiet:
        return (
            subprocess.run(command, check=False, cwd=cwd, env=environment()).returncode
            == 0
        )
    with tempfile.TemporaryFile() as output:
        ended = subprocess.run(
            command,
            check=False,
            cwd=cwd,
            env=environment(),
            stdout=output,
            stderr=output,
        )
    if ended.returncode:
        print(
            f"::error::{name} found something, or did not run. To repeat it: {repeat}"
        )
    return ended.returncode == 0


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


def fuzz(chosen: list[str], seconds: int, checked: bool, quiet: bool) -> bool:
    good = True
    for target in targets(chosen):
        command = [*CARGO, "fuzz", "run", "--fuzz-dir", str(FUZZ)]
        # As users have it. With the checks of a debug build, an overflow or a broken rule of
        # the standard library ends the program, before it can do what it does in a release.
        command += [target] if checked else ["--release", target]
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
        good &= run(command, quiet=quiet, name=target, repeat=repeat, cwd=NATIVE)
    return good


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


def coverage(chosen: list[str], output: Path, quiet: bool) -> bool:
    """What the inputs that fuzz() collected reach, for ci/unsafe_blocks.py."""
    output.mkdir(parents=True, exist_ok=True)
    good = True
    for target in targets(chosen):
        command = [*CARGO, "fuzz", "coverage", "--fuzz-dir", str(FUZZ)]
        command += ["--target-dir", str(TARGET / "coverage"), target]
        command.append(corpus(target))
        repeat = f"python native/fuzz/run.py coverage {target} --output DIRECTORY"
        if not run(command, quiet=quiet, name=target, repeat=repeat, cwd=NATIVE):
            good = False
            continue
        built = TARGET / "coverage" / host() / "release" / target
        profile = FUZZ / "coverage" / target / "coverage.profdata"
        export(profile, [built], output / f"{target}.json")
    return good


def calls(what: str, seconds: int, sanitizer: str, quiet: bool) -> bool:
    """python/calls.py in a Python with the sanitizer, without libFuzzer."""
    manifest = FUZZ / "python" / "Cargo.toml"
    command = [*CARGO, "run", "--release", "--manifest-path", str(manifest)]
    command += ["--bin", "python", "--target", host()]
    if sanitizer == "thread":
        command.append("-Zbuild-std")
    os.environ["RUSTFLAGS"] = f"-Zsanitizer={sanitizer} --cfg fuzzing"
    repeat = f"python native/fuzz/run.py calls {what} --sanitizer {sanitizer}"
    return run(
        [*command, "--", what, str(seconds)],
        quiet=quiet,
        name=f"calls {what} ({sanitizer})",
        repeat=repeat,
        cwd=NATIVE,
    )


def tests(
    of: str,
    only: list[str],
    output: Path | None,
    target: str,
    sanitizer: str,
    under: str,
    quiet: bool,
) -> bool:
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
        good = run(
            [*command, "--", "--test-threads=1", *only],
            quiet=quiet,
            name=f"tests of the {of}",
            repeat=repeat,
            cwd=NATIVE,
        )
        if not good or output is None:
            return good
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
    return True


def miri(quiet: bool) -> bool:
    """The targets that need no Python, over made-up inputs, by the rules of Rust itself. Not
    the library's tests, but for one: they try every length, which takes Miri hours."""
    test = [*CARGO, "miri", "test", "--locked"]
    kernels = [*test, *WITHOUT_PYTHON[:3], "--bins", "--", "made_up_inputs"]
    # Miri's processor has only what the program is built for.
    runs = {
        "kernels": ("", kernels),
        "kernels with AVX2": ("-Ctarget-feature=+ssse3,+avx2", kernels),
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
        ),
        "a batch": ("", [*test, "--lib", "the_kernel_can_follow"]),
    }
    os.environ["MIRIFLAGS"] = "-Zmiri-disable-isolation"
    good = True
    for name, (flags, command) in runs.items():
        os.environ["RUSTFLAGS"] = flags
        good &= run(
            command,
            quiet=quiet,
            name=f"Miri, {name}",
            repeat="python native/fuzz/run.py miri",
            cwd=NATIVE,
        )
    return good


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
        command.add_argument("--quiet", action="store_true")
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
    quiet = cast(bool, given.quiet)
    if given.command == "fuzz":
        good = fuzz(
            cast(list[str], given.targets),
            cast(int, given.seconds),
            cast(bool, given.checked),
            quiet,
        )
    elif given.command == "coverage":
        output = cast(Path, given.output).resolve()
        good = coverage(cast(list[str], given.targets), output, quiet)
    elif given.command == "calls":
        what, sanitizer = cast(str, given.what), cast(str, given.sanitizer)
        good = calls(what, cast(int, given.seconds), sanitizer, quiet)
    elif given.command == "miri":
        good = miri(quiet)
    else:
        good = tests(
            cast(str, given.of),
            cast(list[str], given.only),
            given.output and cast(Path, given.output).resolve(),
            cast(str, given.target) or host(),
            cast(str, given.sanitizer),
            cast(str, given.under),
            quiet,
        )
    return 0 if good else 1


if __name__ == "__main__":
    sys.exit(main())
