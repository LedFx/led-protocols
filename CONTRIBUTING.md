# Contributing

## Build

You need rustup 1.28 or newer, a C linker, and [uv](https://docs.astral.sh/uv/) or
[mise](https://mise.jdx.dev). `rust-toolchain.toml` has the version of Rust. The build uses
PDM's setuptools hook with setuptools-rust, and the locked dependencies of Cargo.

With mise, which brings uv and the other tools in the versions that CI uses, but not Rust:

```sh
rustup toolchain install
mise install
mise run setup                           # builds the extension into .venv
mise run test                            # the tests that need nothing else
mise run check                           # ruff, Pyrefly, actionlint, zizmor, ...
mise run fix                             # repairs what can be repaired
mise exec -- hk install --mise           # optional: git checks each commit
```

With uv alone:

```sh
rustup toolchain install
uv sync --locked --group dev --python 3.12
uv run --locked --group dev python -m pytest tests -m "not native_probe and not hue_oracle" --deselect tests/test_distribution.py::test_installed_hue_api_and_typing_probe
uv run --frozen --only-group dev --python 3.12 python ci/check_types.py
uv run --frozen --only-group dev ruff check .
uv run --frozen --only-group dev ruff format --check .
uv build
```

After a change in `native/` build again with
`mise run setup --reinstall-package led-protocols`, or the same option for `uv sync`. `setup`
alone keeps the old extension. Release builds hold no debug information: a
panic still names its source line, but a native backtrace has function names only. For its
lines build with `CARGO_PROFILE_RELEASE_DEBUG=1`.

## Checks

The checks run in [hk](https://hk.jdx.dev), which has no build for Intel Macs. There, `check`
and `fix` don't work: use the uv commands, and leave the other checks to CI. Most checks come
from [LedFx/.github](https://github.com/LedFx/.github#checks). `hk.pkl` names its commit and
adds Pyrefly.

Types are strict in every Python file and stub: the package, tests, `ci/`, `scripts/`, the build
hook and the receiver's checks. There is no baseline and no explicit `Any`. Ruff's ANN rules want
annotations on all parameters and returns. A test puts untyped files into these folders and
checks that both tools refuse them. NumPy and setuptools-rust are in the dev group so that the
types resolve without a build of the native library.

## Tests

`mise run test` leaves out

- the tests in `ci/`: `uv run --locked --group dev python -m pytest ci`
- the Rust tests: `cargo test --locked` in `native/`
- `native_probe` and `hue_oracle`, which need the headers of OpenSSL 3 (below)
- one that needs an installed wheel.

Tests send to loopback only, or in a network namespace of their own. Those need Linux and
Python 3.12 or newer, and are skipped where the system forbids it, as Ubuntu does since 24.04.
To run them there, allow it until the next restart:
`sudo sysctl -w kernel.apparmor_restrict_unprivileged_userns=0`.

Property tests use [Hypothesis](https://hypothesis.readthedocs.io). `tests/conftest.py` takes
away its time limits for all of them, since some computers in CI are very slow. So keep an
example small: bound what a test draws.

`tests/test_docs.py` runs every `python` block of the documentation by itself, with the
lights' addresses changed to 127.0.0.1. In an example write a light's address as `192.0.2.10`,
which is reserved for documentation. Another address fails the test.

[`tests/reference/`](tests/reference/README.md) has simulated lights, each made from the
light's own source or its maker's specification, and the rules for a new one.

### The Hue oracle

The Hue tests talk to a DTLS server of their own, made with OpenSSL. It never gets into a
wheel.

```sh
uv run python ci/build_hue_oracle.py --output /tmp/hue-oracle --openssl-prefix /usr
HUE_ORACLE=/tmp/hue-oracle mise exec -- uv run --locked --group dev python -m pytest tests -m hue_oracle
```

The script prints the versions of the headers, the linked library and the OpenSSL command. It
fails if the headers, import libraries, compiler or command are missing. Without
`--openssl-prefix` it takes the system's OpenSSL 3 on Linux, Homebrew's `openssl@3` on macOS,
and on Windows `%ProgramFiles%\OpenSSL`, as on
[GitHub's runners](https://github.com/actions/runner-images), with the x64 tools of Visual
Studio.

### The lock gate

The private `_TestLockGate` and `Engine._test_hold_lock` let a test hold the real lock of an
engine for at most 30 seconds, while Python has a separate signal to let it go. `send`,
`service` and `close` take the lock as they always do. This shows that the GIL is free while
one waits for the lock. It says nothing about speed. No frame looks at the gate, and the
helper lets the lock go before it takes the GIL again, also after a timeout.

The private `_native` module and the `_test_*` methods are not part of the API.

## Documentation

`README.md` is also the page on PyPI, so its links are full addresses. Each protocol has a page
in `docs/protocols/` and a row in the README's table. Correct the page in the pull request that
changes what the sender does.

The website is made of the same files, with the README as its first page:

```sh
mise run docs                            # then open build/docs/index.html
```

It looks like [LedFx's](https://docs.ledfx.app). The build fails on any warning, such as a link to a
page or a heading that isn't there. A new page needs an entry in `docs/index.md`, but a protocol's
page doesn't. In `docs/` a link is relative, also to a file outside of it: `docs/conf.py` makes
each work on the website too.

### How we write

[LedFx's rules](https://docs.ledfx.app/en/latest/developer/docs.html#how-we-write) hold here too, but
our readers are programmers. What matters most:

- **Each fact is on one page,** and the others link to it. What all senders do is in
  `docs/senders.md`, and a protocol's page has only what is different there.
- **Every claim has a source**: our code, a measurement with its date and computer, or the maker's own
  document. Under **Sources** a protocol's page names them, each at a commit, a version or a date. If
  nobody has tried something on a real light, say so.
- **Write for today.** What changed is in the changelog and on the page for moving to a version.
- **Short sentences and plain words**, and "color".

## License of contributions

The library is under `MIT OR Apache-2.0`. Unless you say otherwise, what you contribute is under
both licenses too, as section 5 of the Apache license has it, without further terms. Don't bring
code of others under another license into the library. Simulated lights may have it, with the
[rules for them](tests/reference/README.md#rules).

The LedFx logo was designed by Matthew Bowley. It is not under this library's licenses: see
[Using the logo](https://github.com/LedFx/branding#using-the-logo).

## Pull requests and CI

The title is a [Conventional Commit](https://www.conventionalcommits.org), since it becomes the
commit on `main` and the line in the changelog. CI checks it. Two checks are required:
`CI passed` and `Conventional PR title`.

CI builds 56 wheels: seven Pythons (3.11 to 3.15, 3.14t and 3.15t) for Linux on x86-64, ARM64
and ARMv7, Alpine on x86-64 and ARM64, Windows on x86-64, and macOS on Intel and ARM64. What runs
when:

| | |
| --- | --- |
| Pull request | Everything, but Intel macOS only if native or packaging code changes, and for Alpine only the wheels for Python 3.14. |
| Merge queue | Lint, the Rust tests, and the Linux x86-64 (glibc) and Windows wheels on Python 3.11 and 3.15. |
| `main`, tags, weekly, started by hand | Everything. |
| A release's version bump, or the changelog alone | Lint. Its tag runs everything before publishing. |

So a fault on Intel macOS or with another Python on Alpine alone, or one that the [merge queue](https://github.com/LedFx/.github/blob/main/docs/merge-queue.md)
doesn't look for, can show after a merge, but not after a release. If you change how the Intel
jobs run, start CI by hand on your branch.

Wheels are tested where they are installed, without a checkout on the import path. They must
have the native engine and no LedFx, and free-threaded Pythons must keep the GIL off, also while
threads send at the same time. cibuildwheel itself runs only the two smoke scripts,
`ci/native_wheel_smoke.py` and `ci/hue_wheel_smoke.py`, and the runtime jobs run the test suite
on each wheel. That makes 35 cells of Python and platform, all with the Hue oracle.

The 14 wheels for Alpine (musl) come from the same jobs as the others for x86-64 and ARM64. The
suite runs on one of them, for Python 3.14 on x86-64, in `python:3.14-alpine`. They link GCC's
unwinder statically, since that image has no `libgcc_s`.

ARMv7 wheels are built and tested in 32-bit containers on ARM64 runners, under QEMU where the
runner can't run 32-bit code. PyPI has no NumPy wheels for ARMv7. So each of the seven is
installed and its extension loaded, and the one for Debian's Python 3.13 runs the smoke scripts
and the suite too, without the Hue oracle.

Repaired wheels are audited with `auditwheel show`, `delocate-listdeps` or
`dumpbin /DEPENDENTS`. A wheel may have nothing at its top level but `led_protocols` and its
`.dist-info`, since others share the folder it is installed into. OpenSSL, mbedTLS, AWS-LC or the
test oracle in one blocks the release. DTLS comes from the locked `rtc` crates with `ring` only.
The audit's artifact has the commit and the SHA-256 of each wheel.

The source distribution has the Rust sources, the locked dependencies, the build hook, the
documentation, the tests with their fixtures, and the CI scripts. It leaves out the simulated
lights under a copyleft license and their tests, the program in `native/bench/registered_io`, and
the website's font and logo.
`excludes` in `pyproject.toml` names them. CI builds and tests it outside a checkout.

Which wheels are built is set in `[tool.cibuildwheel]` in `pyproject.toml`, and on which runner
in `[[tool.release-ci.targets]]`. cibuildwheel's version is pinned once, in the `wheel-build`
group: change it together with `uv.lock`. PyO3 supports free-threaded 3.13t no more since 0.29
([changelog](https://pyo3.rs/v0.29.2/changelog.html), #5865).

The oldest macOS for a wheel comes from both Rust and Python: on Intel 10.12 for CPython 3.11,
10.13 for 3.12 and 3.13, and 10.15 from 3.14 on, and on ARM64 11.0. These are what the build aims
at. NumPy may need a newer one.

### Licenses of the crates

`LICENSE-THIRD-PARTY.txt` has the licenses of the Rust crates, and of the parts of Rust's standard
library, that are compiled into a wheel on any platform. It is in every wheel and in the source
distribution. CI fails if it is not current: when a crate comes or goes, when a license text
changes, or sometimes with a new version of Rust. Then run

```sh
mise run licenses                        # or: uv run --no-project --python 3.12 python ci/third_party_licenses.py
```

and look at what changed: a crate under a new kind of license needs a decision. If a crate is
published without its license file, take the file from its repository into `ci/licenses/`.

## Releases

Renovate keeps the locked versions up to date, with the settings in `LedFx/renovate-config`.

Release Please opens a pull request with the next version in the Python, Rust and lock files.
**Merging it is the release.** Add it to the merge queue only when the queue is empty: what is
ahead of it would be in the release but not in its notes.

1. Release Please makes the tag and a draft release, with the token of the automation App.
2. The tag starts `.github/workflows/ci.yml`. It stops at once if the tag and the versions in
   `pyproject.toml`, `__init__.py`, `native/Cargo.toml`, both lock files and the release manifest
   differ.
3. All six platforms are built, and the 44 installed wheels (35, one on Alpine, and
   eight on ARMv7), the source distribution and the Rust and Hue tests must pass.
4. One job publishes the files of this same run with the
   [shared release steps](https://github.com/LedFx/release-ci), pinned by SHA. It checks that no
   wheel is missing, the metadata, the tag and the hashes, uploads to PyPI, checks GitHub's
   provenance for `ci.yml`, and last turns the draft into the release.

Nothing is built again for publishing. Pull requests, branches, weekly runs and runs by hand
can't publish, not even on a tag. One publishing job runs at a time.

PyPI trusts the owner `LedFx`, the repository `led-protocols`, the workflow `ci.yml` and the
environment `pypi`. Only the publishing job has `id-token: write`. There is no PyPI token. The App's
token writes contents and attestations on GitHub. The uploader gets a copy of the files in
`pypi-dist/` and leaves its `.publish.attestation` files there, so `dist/` stays as it was tested.

### When publishing fails

Run the failed jobs of the same run again, and don't build the version anew. Files that are
already on PyPI with the same SHA-256 are kept. A different hash, a missing draft or an unexpected
file stops the job, and it overwrites nothing. The run's artifacts have the snapshot and the
attestations. The [recovery guide](https://github.com/LedFx/release-ci#failure-and-recovery) has
the details.

If the repair needs a change to a workflow or a pinned action, release a new patch version: a run
that is started again keeps its old commit and pins. Leave the failed version's tag and draft as
they are. A newer draft or release keeps an older version from becoming "latest", also if that
draft was given up.

Releases from before this process have no attestations.

## The way of a frame

`native/src/input.rs` takes a common frame, which needs nothing from Python, and the `send` of each
sender tries that first: `send_common`, or `common_pixels` for what only makes bytes. It does
nothing for another frame and says so. Only then Python checks the frame, makes an array of it that
the native code takes, and raises the errors. `tests/test_common_frames.py` sends every kind of
frame both ways and compares the packets and the errors. Add a new sender to it.

What all senders have in common is the class `Sender` in `src/led_protocols/_sender.py`. Each has its
own `send`, which calls the engine directly: another Python call in between costs a small frame several
percent. Tests make a sender inside `_on_wire(Wire(...))` to keep its datagrams, to send them to
127.0.0.1 in place of the light, or to set the clock. `tests/test_sender_pattern.py` has the rules for
all of them: add a new sender to its table, and to that of `tests/test_wrong_calls.py`, which calls
them with wrong settings.

A release build is one unit with link time optimization (`[profile.release]` in
`native/Cargo.toml`), so measure with `--release`.

## SIMD

Levels become bytes in `native/src/convert.rs`, with one kernel for `float32` and one for `float64`.
Every kernel looks at every level, and there is no way around the check. Which one runs is decided
when the program runs. Nothing is built for the CPU of the build computer.

| | x86-64 | AArch64 | Others |
| --- | --- | --- | --- |
| Levels to bytes | AVX-512 (F, DQ, BW, VL), AVX2 or SSE2 | the compiler's loop | portable |
| Changed LEDs of `float64` (`change_mask.rs`) | AVX2, or the compiler's loop | the compiler's loop | portable |
| Order and white of bytes (`color.rs`), also for OpenRGB | SSSE3 | NEON for white on Linux | portable |
| Check bytes of AWA (`check_bytes.rs`) | AVX2 | portable | portable |
| White of Art-Net floats (`color.rs`) | the compiler's loop | NEON on Linux | portable |

"The compiler's loop" means plain Rust that was measured at least as fast there. ARMv7 uses the
portable code. Rare types (`float16`, `longdouble`, other integers) go through NumPy.

Packing has faster routes too, all plain Rust: Art-Net copies groups of up to 32 channels
with a route of its own on x86-64. OpenRGB fills a buffer made in advance from 128 LEDs on, on the
platforms where that was measured (x86-64 without Intel macOS, and ARM64). Adalight and AWA use
`color.rs`, and one copy for RGB. Everything else uses the plain version.

A new kernel needs a portable version, a test that compares the two over many lengths and
alignments, a place among the kernels in `native/fuzz/kernels`, and a benchmark. Keep it only
where it is measured faster.

## Memory safety

`python ci/unsafe_blocks.py list` names every `unsafe` block and function. Write above each one what
it needs and who sees to that. `native/fuzz` has the programs that check it. It is a crate of its
own, for [cargo-fuzz](https://rust-fuzz.github.io/book/cargo-fuzz.html), which no build of the
library uses and the source distribution leaves out.

| Targets | What runs | Compared with |
| --- | --- | --- |
| `kernels_*` | each SIMD kernel of the processor, next to memory that nobody may touch | a plain loop |
| `transport_*` | batches of datagrams, and the recorder | what was given, and what the system was told |
| `python_answers`, `python_dtls` | what a LIFX, Yeelight or WiZ light or a Hue bridge sends, or anybody else | a model of the protocol |
| `python_calls` | calls of every sender and encoder from Python: frames in all forms, buffers whose fields don't fit, calls within calls | the same levels as bytes, and simple encoders |

They need Linux, a nightly Rust, a C++ compiler and cargo-fuzz:

```sh
rustup toolchain install nightly --component llvm-tools --component rust-src
cargo install cargo-fuzz --locked
mise run fuzz --seconds 60               # every target, for 60 seconds each
mise run fuzz kernels --seconds 600      # those of one area, or one target
```

This builds the library as a release has it. `--checked` also turns on the checks for overflows
and those of the standard library. They find some faults earlier and hide others, so CI does both.
The transport's targets send to loopback and to multicast groups: run them in a network namespace
(`unshare -rn`, with `lo` up) if others are on your network. Under WSL with mirrored networking they
need one in any case: there 127.0.0.1 leads through Windows, and they can fail.

`native/fuzz/run.py` has more: threads, also on a Python without a GIL, with AddressSanitizer or
ThreadSanitizer, the library's tests with AddressSanitizer or on an emulated processor, and the
coverage of each. The targets of the kernels and of the transport run without cargo-fuzz too, over
made-up inputs: `run.py tests targets` does that on any processor, and `run.py miri` under Miri.

The sanitizers see the library and its crates, but not what Python and NumPy do themselves. They
find a read past a frame, as the sanitizer knows where NumPy's memory ends, but not a race with
NumPy's own writes.

### When a target finds something

cargo-fuzz keeps the input in `native/fuzz/artifacts/TARGET/`. In `native/`

```sh
cargo +nightly fuzz run -O TARGET fuzz/artifacts/TARGET/crash-...   # does it again
cargo +nightly fuzz tmin -O TARGET fuzz/artifacts/TARGET/crash-...  # makes it smaller
```

Leave `-O` out for what `--checked` found.

If somebody else's frame, packet or call could do harm with it, tell the maintainers in private, and
open no issue and no pull request before they answer. Then make a test of it that fails without the
repair, where the other tests of that code are: `native/tests/` for a kernel, a parser or the
transport, and `tests/` for a call from Python. Add the small input to
`native/fuzz/seeds/TARGET.txt` too, as a line of hex digits (`xxd -p -c 0 FILE`). All runs start
from these.

### In CI

Each pull request tries the kernels and the transport with made-up inputs, and compiles the other
targets, which call functions inside the library. `memory-safety.yml` does the rest, every week and
by hand. It fuzzes on x86-64 and ARM64, runs the tests with AddressSanitizer on Linux, Windows and
macOS, and the kernels on emulated processors with and without AVX2 and AVX-512. Its last job
compares all that ran with the list of the unsafe code. A block that nothing reached fails it, so a
new one needs a test or a target. What can't be reached stands in `ci/unsafe_exceptions.toml` with
the reason.

Its log shows all that a run finds, with the command to repeat it. The inputs that a fuzzer found are
also in the run's artifacts, as `found-...`. The last line of a step says whether the run found
something or did not run, because it could not be built or started.

## Benchmarks

[BENCHMARKS.md](BENCHMARKS.md) compares whole senders with other libraries. `scripts/benchmark` makes
it, and its [README](scripts/benchmark/README.md) has the commands. After a change to a sender,
`uv run --locked releases 0.12.0 .` in that folder compares it with a release. Measure both on the
same computer at the same time: numbers of another day or computer can't be compared. Run it before
each release too.

A pull request that changes the code of a send also gets the job "Count the instructions", with a
table in its summary: how many instructions 36 calls of the senders and encoders took before and
after, the largest change first. It informs, and blocks nothing. To run it here, on Linux with
Valgrind and Rust:

```sh
uv run --frozen --only-group dev --python 3.12 python ci/send_cost.py origin/main
```

It compares that commit with your files as they are. What changed by more than 1 % is marked. The
1 % comes from measurements of 2 January 2027 on x86-64. Two builds of the same commit differed by at most
0.2 %, and a DDP sender that was made 2 % slower on purpose was 2 % slower in the table. A change in code
that no case calls made at most 0.4 % once, and another one moved OpenRGB by 1.6 %, probably
because the compiler then builds the rest a little differently too. So a mark says where to look, not that something is wrong.

It sees only our own code, from the call in Python to the finished packets. It doesn't see:

- the system's share, which is most of the time of a frame. A change that saves system calls looks
  like nothing here, or like more work;
- time. An instruction can take a part of a cycle, or hundreds when its data is not in the cache;
- other processors. ARM and AVX-512 have code of their own, and Valgrind simulates AVX2.

The benchmarks of the kernels are tests that are left out by default:

```sh
cd native
cargo test --locked --release --lib convert::tests::benchmark_supported_kernels -- --ignored --exact --nocapture --test-threads=1
```

The workflow "Manual SIMD validation and measurements" (`simd-benchmark.yml`) is started by hand. It
runs on Linux x86-64 and ARM64, macOS Intel and ARM64, and Windows. It tests the kernels and
measures them against the scalar code. Then it compares whole calls of today's build with the pinned
build of `12d9030`. Or choose one runner, and another commit to compare with. The wheels, programs,
sources and their SHA-256 are frozen before and checked after. It releases nothing, and no release
waits for it.

Say what a number is of. A kernel's time has neither the copy of the frame nor the packing and the
way through Python. A whole call has them. Neither says how many frames a network or a light takes.
Runners are shared, so a small difference proves nothing. 32-bit ARM has not been measured.

What was found so far:

- [Whole calls on five platforms](https://github.com/LedFx/led-protocols/actions/runs/37236053291)
  are why the packing routes above are used where they are. 128 LEDs is a careful choice,
  not the measured best. Adalight was measured in BRG, and in RGB separately, when it still had
  code of its own for the order.
- With 50,000 LEDs in RGB, encoding for Adalight took about as long as plain NumPy code for `uint8`.
  For `float64` it reached only about 0.38 times the throughput. The NumPy code checks less and
  doesn't copy the frame.
- A frame of OSC that doesn't change still costs a copy, as the sender copies it before it compares.

`validation/` lists the evidence of earlier measurements, and the commit that has it.
[`docs/speed-ideas.md`](docs/speed-ideas.md) has ideas that were measured and left out. Add yours there.

### The recorder

`native/bench/receiver` has `ledfx-receiver`, a program that records what reaches a port of
127.0.0.1, with the time of each packet, in a file that Wireshark opens. It knows no protocol.
Its [README](native/bench/receiver/README.md) has how to use it and what the times mean.
