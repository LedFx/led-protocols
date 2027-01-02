# Comparing senders

Compares `led-protocols` with other senders of the same protocols, and with its own older
versions. The results, and what they don't tell, are in [BENCHMARKS.md](../../BENCHMARKS.md).

It needs Linux with network namespaces ([CONTRIBUTING.md](../../CONTRIBUTING.md#tests) says how to
allow them on Ubuntu), Rust, [uv](https://docs.astral.sh/uv/), and from Debian or Ubuntu
`git build-essential iproute2 ethtool libglib2.0-0t64`. About 2 GB of memory are enough to measure.

```sh
cd scripts/benchmark
uv run --locked senders                        # everything: about two hours
uv run --locked senders --only sacn/1000       # one protocol and size
uv run --locked senders --python-only          # without QLC+, OLA and the C client
uv run --locked senders --sender sacn --into results/FOLDER    # one sender again
uv run --locked senders --quick                # only the checks: about 15 minutes
uv run --locked tables results/FOLDER          # the tables again, without measuring
uv run --locked releases 0.12.0 .              # our versions, and this checkout
uv run --locked prepare                        # only download and build, for later
```

A run has three parts, and `--part` chooses among them:

- `speed`: one frame after the other, as fast as it goes.
- `calls`: one call at 60 frames a second. The program sleeps in between, as real ones do, and only
  the call is timed. That takes far longer than in a tight loop.
- `steady`: 60 frames a second over loopback, with what arrives, when, and what a light shows.

To measure only our own rows again after a change, and plain Python next to them:

```sh
uv run --locked senders --into results/FOLDER \
    --sender led-protocols --sender "led-protocols with sync" \
    --sender "led-protocols, float32" \
    --sender "plain Python" --sender "plain Python, float32"
```

The tables say when each sender was measured. Measure one foreign sender of each protocol again in
another folder at the same time: if its numbers moved, so did the computer, and the old rows don't
belong next to the new ones.

Each command writes a folder in `results/`, with a file for each round of a case as soon as it is
done, and the tables in Markdown at the end. The files in `speed/` are in the format of
[pyperf](https://pyperf.readthedocs.io), whose own commands read them, such as
`uv run pyperf stats`.

`tables` writes what is in [RESULTS.md](RESULTS.md).

## What stops a run

A full run first sends every sender once through these checks, which `--quick` does alone, and
stops if one fails:

- One frame has to show on the simulated light.
- No sender reports an error or connects again, and every packet arrives.
- A sender that wastes 20 µs in each call has to come out about 20 µs slower.
- With `--like FOLDER`: no sender but ours differs from those earlier results by more than 1.5
  times, or what `--within` says.

Later it stops when more than a tenth of the cases go wrong after a round, and with `--stop-above 7`
when the load average is higher, as somebody else uses the computer then. What was measured until
then stays in the folder. Measure the missing parts with `--into`, `--only` and `--part`.

`releases` first checks that all versions send the same bytes.

The tables leave a case out, and say why, when its sender reported an error or connected again, when
packets were lost without `netem`, or when its rounds differ by more than 5 %. Measure such a case
again with `--into`.

On an AMD Zen 3 processor the tight loop has two speeds for some senders, up to a fifth apart (Ryzen 7
5800X, Linux 6.12.124, 2 January 2027). The kernel copies a packet with one instruction, `rep movsb`.
That one is slow when the packet of the program and the buffer of the kernel start at nearly the same
place in their pages of 4 KiB, and the packet begins at bytes 13 to 43 of a cache line. The
kernel keeps using one buffer, also for the next process, so a whole round can be slow or
fast. It hits each sender with other buffers, so no setting is fair to all. Such a case is left out like
any other.

## What it needs

The first run downloads the sources of QLC+, OLA and openpixelcontrol at the commits in
[`native.py`](src/benchmark/native.py), and Qt's base module for QLC+ (about 200 MB). All of it
stays in `.build/`.

Many systems allow a socket only a small receive buffer. Then packets are lost that no fast receiver
would lose, and the largest frames can't be checked. Allow more until the next restart with
`sudo sysctl -w net.core.rmem_max=16777216`.

Everything is sent within a network namespace without a real card, so no packet leaves the
computer and no port is taken. The two dummy cards are in [`network.py`](src/benchmark/network.py).

There is no command for a real card yet. Only `calls` makes sense there: a tight loop fills the
cable, and then measures the cable.

## Another sender

To add a sender: pin it in `pyproject.toml` or `native.py`, describe it in
[`cases.py`](src/benchmark/cases.py) and write its class in
[`adapters.py`](src/benchmark/adapters.py). Call it as its own documentation does. Before
anything is measured, one frame of each sender has to show on a simulated light.
