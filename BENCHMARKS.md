# Benchmarks

How long `led-protocols` needs to send a frame, beside other senders of the same protocols.

These are the numbers of version 0.13.0, measured on 2 January 2027, before its release, at commit `5f3d1e7`.
What was added after that doesn't change these sends: with 170 and 1,000 LEDs each needs the same number of
instructions in our code, within 0.2 %.

What was measured: a virtual machine on a Ryzen 7 5800X with Debian 13, nothing else running, and a
network card of Linux that throws the packets away. No real network and no light took part. So the
numbers say how much work a sender is, not how many frames your lights take.
[How it was measured](#how-it-was-measured) has the rest.

## At 60 frames a second

This is what a program pays that sends a frame, sleeps, and sends the next one 16.7 ms later.
Microseconds for one frame, the median. Less is better.

| Protocol | Sender | 170 LEDs | 1,000 LEDs | 10,000 LEDs |
| --- | --- | ---: | ---: | ---: |
| sACN (E1.31) | **led-protocols** | 11.2 | 13.2 | 21.2 |
| | OLA | 10.8 | 27.7 | 195 |
| | QLC+ | 11.9 | 29.4 | 204 |
| | sacn | 99.6 | 383 | 2,880 |
| | PyArtNet | 211 | 1,104 | 9,136 |
| | plain Python | 11.4 | 26.8 | 171 |
| Art-Net | **led-protocols** | 10.9 | 12.9 | 17.6 |
| | QLC+ | 12.3 | (1) | (1) |
| | stupidArtnet | 16.2 | 38.1 | 237 |
| | PyArtNet | 208 | 1,100 | 9,058 |
| | plain Python | 11.4 | 26.8 | 172 |
| DDP | **led-protocols** | 10.6 | 12.1 | 15.6 |
| | aioddp | (1) | 54.4 | 145 |
| | plain Python | 11.3 | 19.3 | 72.1 |
| WLED's UDP realtime | **led-protocols** | 10.8 | 12.4 | 16.9 |
| | plain Python | 11.2 | 18.7 | 70.7 |
| Open Pixel Control | **led-protocols** | 10.5 | 12.2 | 25.1 |
| | plain Python | 11.1 | 13.3 | 26.0 |
| OSC, one message for each LED | **led-protocols** | 28.2 | 88.8 | |
| | pyliblo3 | 646 | 3,097 | |
| | python-osc | 1,429 | 7,193 | |
| | oscpy | 1,495 | 7,749 | |
| | plain Python | 460 | 2,219 | |
| OSC, one message for all LEDs | **led-protocols** | 11.9 | 18.7 | |
| | python-osc | 893 | 4,956 | |
| | plain Python | 27.0 | 34.2 | |

(1) Its rounds differed too much: see [what is left out](#what-is-left-out).

- **With 170 LEDs nobody is ahead by much** in the first five protocols. That is one packet, and most of its
  time is the system's. In sACN OLA is a little faster than `led-protocols`, and plain Python is as fast.
- **With 10,000 LEDs `led-protocols` is 9 times as fast as the fastest other library**: OLA for sACN, and
  aioddp for DDP. That holds at 60 frames a second, to one address, and with a network card that
  [cuts the packets itself](docs/sending.md#one-send-for-many-packets). The card here only takes them, and
  a real one was not measured. For Art-Net we give no such factor, as QLC+ is left out there.
- Plain Python is faster than most libraries. Against it `led-protocols` is 10 times as fast in Art-Net, 8 times
  in sACN and 5 times in DDP.
- With synchronization packets sACN takes 14.1, 16.2 and 24.5 µs.
- To multicast groups, the usual way of sACN, [the packets can't be sent in one piece](docs/sending.md#one-send-for-many-packets).
  Then these factors don't hold. That was not measured.
- A frame of Open Pixel Control is one packet of any size, so there is nothing to cut, and plain
  Python is nearly as fast.

## One frame right after another

The same calls in a tight loop, in microseconds. No program for lights works like this. It shows
what a call costs when everything it needs is still in the processor's fast memory.

| Protocol | Sender | 170 LEDs | 1,000 LEDs | 10,000 LEDs |
| --- | --- | ---: | ---: | ---: |
| sACN (E1.31) | **led-protocols** | 2.33 | 2.92 | 7.73 |
| | OLA | 2.53 | 15.3 | 150 |
| | QLC+ | 2.64 | 15.9 | 157 |
| | plain Python | 2.37 | 13.4 | 130 |
| Art-Net | **led-protocols** | 2.30 | 2.86 | 6.03 |
| | QLC+ | 2.72 | 16.3 | (1) |
| | stupidArtnet | 3.20 | 18.2 | 179 |
| | plain Python | 2.35 | 13.4 | 129 |
| DDP | **led-protocols** | 2.27 | 2.71 | 4.80 |
| | aioddp | 8.40 | 16.8 | 91.0 |
| | plain Python | 2.34 | 7.01 | 49.4 |
| WLED's UDP realtime | **led-protocols** | 2.31 | 2.77 | 5.31 |
| | plain Python | 2.30 | 6.86 | 48.7 |
| Open Pixel Control | **led-protocols** | 2.25 | 3.18 | 12.6 |
| | plain Python | 2.31 | 3.33 | 12.9 |

The factors are larger here: with 10,000 LEDs 19 for sACN against OLA and for DDP against aioddp. Again that is to one
address and with a card that cuts. If Linux has to cut the packets, they are 6 and 9. With `float32` and 10,000
LEDs of Open Pixel Control plain Python is a little faster than `led-protocols` (15.8 and 16.5 µs).

A real card limits this loop: 10,000 LEDs of sACN take 332 µs on a cable with
1 Gbit/s. At 60 frames a second the same call takes longer, although the processor runs the same number of
instructions. In the pause other things push the code of the call out of the fast caches, and a
processor that slept takes longest. This was counted for a frame of 170 LEDs of sACN on 1 January 2027.

## Version 0.13.0 beside 0.12.0

Both send the same bytes, which is checked before the clock starts. At 60 frames a second, in microseconds:

| Protocol | LEDs | 0.12.0 | 0.13.0 | Times as fast |
| --- | ---: | ---: | ---: | ---: |
| sACN, with synchronization packets | 170 | 21.1 | 14.0 | 1.5 |
| | 10,000 | 106 | 24.8 | 4.3 |
| Art-Net | 170 | 21.3 | 10.9 | 2.0 |
| | 10,000 | 106 | 17.8 | 6.0 |
| DDP | 170 | 17.0 | 10.7 | 1.6 |
| | 1,000 | 20.9 | 12.1 | 1.7 |
| | 10,000 | 48.8 | 15.9 | 3.1 |
| WLED's UDP realtime | 10,000 | 62.8 | 17.2 | 3.7 |
| Open Pixel Control | 1,000 | 19.7 | 12.4 | 1.6 |
| | 10,000 | 32.3 | 25.6 | 1.3 |
| OSC, one message for each LED | 170 | 256 | 28.7 | 8.9 |
| | 1,000 | 1,285 | 89.0 | 14.4 |

These single calls were measured twice, as something had disturbed the first time, and all numbers are from the second
time. 7 more rows have no number, as their rounds differed by more than 10 % then too, mostly those of
0.12.0. We don't know why.

One frame right after another, with a card that cuts the packets:

| Protocol | LEDs | 0.12.0 | 0.13.0 | Times as fast |
| --- | ---: | ---: | ---: | ---: |
| sACN, with synchronization packets | 170 | 6.15 | 4.13 | 1.5 |
| | 1,000 | 11.9 | 4.75 | 2.5 |
| | 10,000 | 72.8 | 9.55 | 7.6 |
| Art-Net | 170 | 4.67 | 2.29 | 2.0 |
| | 1,000 | 10.6 | 2.88 | 3.7 |
| | 10,000 | 71.8 | 6.05 | 11.9 |
| DDP | 170 | 3.96 | 2.29 | 1.7 |
| | 1,000 | 6.44 | 2.72 | 2.4 |
| | 10,000 | 28.1 | 4.87 | 5.8 |
| WLED's UDP realtime | 170 | 4.55 | 2.32 | 2.0 |
| | 1,000 | 7.76 | 2.77 | 2.8 |
| | 10,000 | 38.1 | 5.38 | 7.1 |
| Open Pixel Control | 170 | 4.05 | 2.25 | 1.8 |
| | 1,000 | 5.03 | 3.23 | 1.6 |
| | 10,000 | 14.7 | 12.7 | 1.2 |
| OSC, one message for each LED | 170 | 191 | 13.5 | 14.1 |
| | 1,000 | 1,108 | 61.9 | 17.9 |
| OSC, one message for all LEDs | 170 | 5.70 | 2.94 | 1.9 |
| | 1,000 | 14.2 | 8.07 | 1.8 |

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
  with DDP and WLED's UDP realtime (3 packets).
- OSC with one message for each LED suffers most: of 170 LEDs 19 % of the frames were whole.
- **There `led-protocols` needs longer to repair the last picture.** It leaves out a picture that doesn't change, and
  [repeats it after a second](docs/protocols/osc.md#frames-that-dont-change). The others sent it again with each
  call. So with 1 % of the packets lost the last picture was right after 1,017 ms, and with the others after 17 ms.

## What is left out

Rounds of the same case may differ by 5 %, or by 10 % for single calls. In the first three rounds of one
frame right after another 16 of 142 cases differed more. We measured those 16 again the same evening, with the same limits, and use the
second result for all of them. 11 were within 5 % then. These 5 were not, in microseconds:

| Sender | Three rounds |
| --- | --- |
| led-protocols, sACN, 50,000 LEDs | 35.7, 36.0 and 41.1 |
| led-protocols, Art-Net, 50,000 LEDs | 38.1, 34.8 and 34.0 |
| led-protocols, DDP, 50,000 LEDs | 22.6, 23.4 and 20.5 |
| QLC+, Art-Net, 10,000 LEDs | 163, 163 and 152 |
| openpixelcontrol in C, 170 LEDs | 9.7, 10.1 and 10.3 |

For our own 50,000 LEDs we know where the time goes: one process is fast and the next one slow, and most of the
difference is in the C library's copying, inside our process. We don't know why it is slower there, nor why the
other two differ.

Without a number at 60 frames a second are QLC+ with 1,000 LEDs of Art-Net, aioddp with 170, `opc.py` with 170, the C
client with 10,000, and plain Python with `float32` and 170 LEDs of Art-Net.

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
