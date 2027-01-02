# Benchmarks

How long `led-protocols` needs to send a frame, beside other senders of the same protocols.

> **Draft.** The numbers on this page are of 1 and 2 January 2027, from before version 0.13.0. One
> run with 0.13.0 replaces them all. The two first tables are a shorter run without most of the
> other libraries.

What was measured: a virtual machine on a Ryzen 7 5800X with Debian 13, nothing else running, and a
network card of Linux that throws the packets away. No real network and no light took part. So the
numbers say how much work a sender is, not how many frames your lights take.
[How it was measured](#how-it-was-measured) has the rest.

## At 60 frames a second

This is what a program pays that sends a frame, sleeps, and sends the next one 16.7 ms later.
Microseconds for one frame, the median. Less is better.

| Protocol | Sender | 170 LEDs | 1,000 LEDs | 10,000 LEDs |
| --- | --- | ---: | ---: | ---: |
| sACN (E1.31) | **led-protocols** | 15 | 18 | 32 |
| | OLA | 13 | 31 | 198 |
| | QLC+ | 16 | 33 | 206 |
| | plain Python | 15 | 31 | 175 |
| Art-Net | **led-protocols** | 12 | 15 | 22 |
| | QLC+ | 15 | 34 | 215 |
| | plain Python | 13 | 29 | 173 |
| DDP | **led-protocols** | 11 | 13 | 18 |
| | plain Python | 12 | 20 | 73 |
| WLED's UDP realtime | **led-protocols** | 11 | 13 | 20 |
| | plain Python | 13 | 20 | 72 |
| Open Pixel Control | **led-protocols** | 11 | 13 | 27 |
| | plain Python | 12 | 15 | 28 |

- **With 170 LEDs nobody is ahead by much.** That is one packet, and most of its time is the
  system's. In sACN OLA is a little faster than `led-protocols`, and plain Python is as fast.
- **With 10,000 LEDs of Art-Net `led-protocols` is 10 times as fast as the fastest other library**,
  QLC+. That holds at 60 frames a second, to one address, and with a network card that
  [cuts the packets itself](docs/sending.md#one-send-for-many-packets). The card here only takes them, and
  a real one was not measured. In sACN it is 6 times as fast as OLA.
- Plain Python is faster than those two. Against it `led-protocols` is 8 times as fast in Art-Net, and 5 times in sACN.
- With a card that leaves the cutting to Linux it is 4.7 times QLC+ for Art-Net (46 µs) and 3.6 times OLA for
  sACN (55 µs).
- To multicast groups, the usual way of sACN, [the packets can't be sent in one piece](docs/sending.md#one-send-for-many-packets).
  Then these factors don't hold. That was not measured.
- A frame of Open Pixel Control is one packet of any size, so there is nothing to cut, and plain
  Python is as fast.

Other libraries in Python take a value for each channel. They were measured in another run on the
same computer. For 1,000 LEDs at 60 frames a second sacn needs 383 µs, PyArtNet about 1,100,
aioddp 53, stupidArtnet 37, and for OSC with one message for each LED pyliblo3 3,100 and python-osc 7,300.

## One frame right after another

The same calls in a tight loop, in microseconds. No program for lights works like this. It shows
what a call costs when everything it needs is still in the processor's fast memory.

| Protocol | Sender | 170 LEDs | 1,000 LEDs | 10,000 LEDs |
| --- | --- | ---: | ---: | ---: |
| sACN (E1.31) | **led-protocols** | 2.3 | 2.9 | 7.6 |
| | OLA | 2.5 | 14.8 | 147 |
| | QLC+ | 2.6 | 15.2 | 151 |
| | plain Python | 2.3 | 12.9 | 126 |
| Art-Net | **led-protocols** | 2.2 | 2.8 | 5.9 |
| | QLC+ | 2.7 | 15.9 | 157 |
| | plain Python | 2.3 | 12.9 | 125 |
| DDP | **led-protocols** | 2.2 | 2.7 | 4.8 |
| | plain Python | 2.3 | 6.8 | 47 |
| WLED's UDP realtime | **led-protocols** | 2.3 | 2.7 | 5.3 |
| | plain Python | 2.3 | 6.6 | 46 |
| Open Pixel Control | **led-protocols** | 2.2 | 3.1 | 12.4 |
| | plain Python | 2.3 | 3.2 | 12.5 |

The factors are larger here, 19 for sACN and 27 for Art-Net with 10,000 LEDs, again to one address and with a
card that cuts. A real card limits this loop: 10,000 LEDs of sACN take 332 µs on a cable with
1 Gbit/s. At 60 frames a second the same call takes longer, although the processor runs the same number of
instructions. In the pause other things push the code of the call out of the fast caches, and a
processor that slept takes longest. This was counted for a frame of 170 LEDs of sACN on 1 January 2027.

## Version 0.13.0 beside 0.12.0

Both send the same bytes, which is checked before the clock starts. The numbers come with the run for 0.13.0.

Two things are not in them. 0.12.0 always sent synchronization packets for sACN, and 0.13.0 does so
[only if you ask](docs/moving-to-0.13.md#art-net-and-sacn): the comparison has them in both. And
0.13.0 leaves out [a picture of sACN that doesn't change](docs/protocols/e131.md#how-often).

## What arrives, and what a light shows

The same senders sent 60 frames a second to a program that recorded every packet, and the
recording was played to the [simulated lights](tests/reference/README.md) of our tests.

- **All packets arrived**, from every sender.
- **The time between two frames is the same for all**: that of the program's own clock.
- **What a light shows depends on the protocol and hardly on the sender.** With 1 % of the packets lost, 92 %
  of the frames of 1,000 LEDs were shown whole with sACN and Art-Net (6 packets for each), and 96 %
  with DDP (3 packets).
- OSC with one message for each LED suffers most: of 170 LEDs 19 % of the frames were whole.

## Every number

[RESULTS.md](scripts/benchmark/RESULTS.md) has all senders, sizes and protocols, the spread, and
which cases were left out and why.

## How it was measured

**The senders.** Each is called as its own documentation does it. All get the same frame, a NumPy
array of `uint8`, and what a library wants instead (bytes, tuples, lists, floats) is made from it as
part of the time. `led-protocols` and plain Python also get `float32`. QLC+, OLA and the C
client of openpixelcontrol are timed in their own C++, and all others from Python, as each is used. So
the time of the others has the call from Python in it.

**The card.** Two of Linux's dummy cards take the packets, count them and throw them away. One says that it
cuts large pieces into packets itself (UDP segmentation offload), and the other leaves that to Linux. The
first never really cuts, as if a real card did it for free.

**At 60 frames a second.** The program sleeps until the next frame is due, copies a new frame as if
it had just computed it, and sends it. Only the call is timed, 200 times in each of three rounds.

**One right after another.** [pyperf](https://pyperf.readthedocs.io) measures in new processes
each time, pinned to one core. The rounds go through all senders in turn. Making the
packets without sending them is in the full results.

**What a light shows.** One loop paces all senders: 300 new pictures, then the last one again. The
lights are made from the lights' own sources: WLED for sACN, Art-Net, DDP and its realtime protocol, and
reference servers for OSC and Open Pixel Control. Linux's `netem` spoils the network, either with
1 % of the packets lost, or with each packet delayed by 0 to 10 ms by itself. The second changes the
order of many packets, which a home network rarely does.

**What is checked.** One frame of each sender has to show on the simulated light first. A sender that
was slowed down by 20 µs on purpose has to come out 20 µs slower. A case is left out, with the reason, if
its sender reported an error, if a packet was missing on the good network, or if its rounds differ by
more than 5 %, or 10 % for single calls.

## What each sender does

- **OLA and QLC+** are programs for stage lights. Only their code for packets is measured, called as they
  call it. OLA sends sACN to multicast groups by itself, and QLC+ leaves out an unchanged universe of Art-Net
  for a while. Here both send every universe to one address.
- **sacn** sends a synchronization packet after each frame. The others don't by default.
- **PyArtNet** sends 25 times a second at most by itself. Here it is asked to send at once.
- **openpixelcontrol** has a client in C and one in Python, `opc.py`. Both use TCP, as most servers
  of this protocol want it. Somebody has to answer them, so they send to a program on the same computer, which adds
  its work to their time. They get no comparison.
- **Plain Python** is [what a program writes that uses no library](scripts/benchmark/src/benchmark/plain.py):
  a header made in advance, `tobytes()` and `socket.send()`. It is no library, and the least one can do.

## What isn't compared, and why

- **LIFX, Nanoleaf, Twinkly, WiZ, Yeelight and Govee:** we looked at lifxlan and aiolifx, which set
  colors and don't stream frames. For the others we haven't looked yet.
- **Hue:** other libraries need a real bridge.
- **Libraries for Rust, and OLA's client for Python**, which only talks to OLA's own server.
- **Multicast and broadcast.** Everything here goes to one address.
- **Windows and macOS.** macOS can't take a frame in one piece, and Windows can.
- **Real network cards and a Raspberry Pi.** We have no numbers for them yet. The senders
  only gain from a card that cuts if [these conditions](docs/sending.md#one-send-for-many-packets) are met.

## Versions

| Sender | Version | License |
| --- | --- | --- |
| [led-protocols](https://github.com/LedFx/led-protocols) | 0.13.0, and 0.12.0 beside it | MIT or Apache-2.0, and GPL-3.0 up to 0.12.0 |
| [OLA](https://github.com/OpenLightingProject/ola) | [3f870a79b69e](https://github.com/OpenLightingProject/ola/tree/3f870a79b69e08a8553df360c82635113c192504) | LGPL-2.1 and GPL-2.0 |
| [QLC+](https://github.com/mcallegari/qlcplus) | 20e54a5145d4 | Apache-2.0 |
| [sacn](https://github.com/Hundemeier/sacn) | 1.11.0 | MIT |
| [PyArtNet](https://github.com/spacemanspiff2007/PyArtNet) | 2.0 | GPL-3.0-or-later |
| [stupidArtnet](https://github.com/cpvalente/stupidArtnet) | 1.6.0 | MIT |
| [aioddp](https://github.com/amattas/aioddp) | 0.1.0 | Apache-2.0 |
| [openpixelcontrol](https://github.com/zestyping/openpixelcontrol) | f97b10278a13 | Apache-2.0 |
| [python-osc](https://github.com/attwad/python-osc) | 1.10.3 | Unlicense |
| [pyliblo3](https://github.com/gesellkammer/pyliblo3) | 0.17.0 | LGPL-2.1-or-later |
| [oscpy](https://github.com/kivy/oscpy) | 0.6.0 | MIT |

Python 3.13.18, NumPy 2.5.5, g++ 14.2.0, Linux 6.12.124. None of their code is in this repository.

## Do it again

It needs Linux. [scripts/benchmark](scripts/benchmark/README.md) says what to install. Nothing leaves your computer.

```sh
cd scripts/benchmark
uv run --locked senders            # all senders: about two hours
uv run --locked releases 0.12.0 .  # our versions
```

Other computers give other numbers, and can give another order. Only compare numbers of one run.
