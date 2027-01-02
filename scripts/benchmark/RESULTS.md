# All results

The tables behind [BENCHMARKS.md](../../BENCHMARKS.md), which says how they were made and what they don't
tell. `led-protocols` is version 0.13.0, measured before its release at commit `5f3d1e7`.

- Computer: AMD Ryzen 7 5800X 8-Core Processor, 12 threads
- System: Linux-6.12.124+deb13-cloud-amd64-x86_64-with-glibc2.41
- Python 3.13.18, NumPy 2.5.5
- Compiler of the senders in C and C++: g++ (Debian 14.2.0-19) 14.2.0
- Largest receive buffer: 16,777,216 bytes (net.core.rmem_max)
- Usual send buffer: 212,992 bytes (net.core.wmem_default)
- Load average while measuring: 0.3 to 6.6

| Sender | Version | Measured | Written in | License |
| --- | --- | --- | --- | --- |
| [led-protocols](https://github.com/LedFx/led-protocols) | 0.13.0 | 2027-01-02 18:24 to 20:51 | Rust | MIT OR Apache-2.0 |
| [led-protocols with sync](https://github.com/LedFx/led-protocols) | 0.13.0 | 2027-01-02 18:24 to 18:46 | Rust | MIT OR Apache-2.0 |
| [led-protocols, float32](https://github.com/LedFx/led-protocols) | 0.13.0 | 2027-01-02 18:25 to 20:52 | Rust | MIT OR Apache-2.0 |
| [plain Python](src/benchmark/plain.py) |  | 2027-01-02 18:24 to 20:51 | Python | MIT OR Apache-2.0 |
| [plain Python, float32](src/benchmark/plain.py) |  | 2027-01-02 18:25 to 20:52 | Python | MIT OR Apache-2.0 |
| [sacn](https://github.com/Hundemeier/sacn) | 1.11.0 | 2027-01-02 18:24 to 18:46 | Python | MIT |
| [stupidArtnet](https://github.com/cpvalente/stupidArtnet) | 1.6.0 | 2027-01-02 18:27 to 20:51 | Python | MIT |
| [PyArtNet](https://github.com/spacemanspiff2007/PyArtNet) | 2.0 | 2027-01-02 18:24 to 18:48 | Python | GPL-3.0-or-later |
| [aioddp](https://github.com/amattas/aioddp) | 0.1.0 | 2027-01-02 18:29 to 18:50 | Python | Apache-2.0 |
| [python-osc](https://github.com/attwad/python-osc) | 1.10.3 | 2027-01-02 18:32 to 18:54 | Python | Unlicense |
| [oscpy](https://github.com/kivy/oscpy) | 0.6.0 | 2027-01-02 18:33 to 18:53 | Python | MIT |
| [pyliblo3](https://github.com/gesellkammer/pyliblo3) | 0.17.0 | 2027-01-02 18:33 to 18:53 | C, from Python | LGPL-2.1-or-later |
| [opc.py](https://github.com/zestyping/openpixelcontrol) | f97b10278a13 | 2027-01-02 18:31 to 18:52 | Python | Apache-2.0 |
| [openpixelcontrol (C)](https://github.com/zestyping/openpixelcontrol) | f97b10278a13 | 2027-01-02 18:32 to 18:52 | C | Apache-2.0 |
| [QLC+](https://github.com/mcallegari/qlcplus) | 20e54a5145d4 | 2027-01-02 18:24 to 18:49 | C++ with Qt | Apache-2.0 |
| [OLA](https://github.com/OpenLightingProject/ola) | 3f870a79b69e | 2027-01-02 18:24 to 20:51 | C++ | LGPL-2.1 and GPL-2.0 |

### In short

QLC+, OLA and openpixelcontrol (C) are timed in their own C++, and all others from Python, so that the cost of the call from Python is in their time. That is how each of them is used.

Microseconds for one frame at 60 frames a second, when the program sleeps in between:

| Protocol | Sender | 170 LEDs | 1,000 LEDs | 10,000 LEDs |
| --- | --- | ---: | ---: | ---: |
| sACN (E1.31) | **led-protocols** | 11.2 | 13.2 | 21.2 |
|  | **led-protocols with sync** | 14.1 | 16.2 | 24.5 |
|  | sacn | 99.6 | 383 | 2,880 |
|  | PyArtNet | 211 | 1,104 | 9,136 |
|  | QLC+ | 11.9 | 29.4 | 204 |
|  | OLA | 10.8 | 27.7 | 195 |
|  | plain Python | 11.4 | 26.8 | 171 |
|  | **led-protocols, float32** | 11.6 | 13.6 | 26.2 |
|  | plain Python, float32 | 15.4 | 31.2 | 178 |
|  | *times as fast as the fastest library* | 0.96 | 2.10 | 9.20 |
|  | *times as fast as plain Python* | 1.02 | 2.04 | 8.07 |
|  | *the same with float32* | 1.33 | 2.30 | 6.79 |
| Art-Net | **led-protocols** | 10.9 | 12.9 | 17.6 |
|  | stupidArtnet | 16.2 | 38.1 | 237 |
|  | PyArtNet | 208 | 1,100 | 9,058 |
|  | QLC+ | 12.3 | (5) |  |
|  | plain Python | 11.4 | 26.8 | 172 |
|  | **led-protocols, float32** | 11.1 | 13.3 | 22.5 |
|  | plain Python, float32 | (5) | 30.9 | 178 |
|  | *times as fast as the fastest library* | 1.12 | (5) | (4) |
|  | *times as fast as plain Python* | 1.04 | 2.08 | 9.76 |
|  | *the same with float32* | (5) | 2.33 | 7.90 |
| DDP | **led-protocols** | 10.6 | 12.1 | 15.6 |
|  | aioddp | (5) | 54.4 | 145 |
|  | plain Python | 11.3 | 19.3 | 72.1 |
|  | **led-protocols, float32** | 10.8 | 12.8 | 20.6 |
|  | plain Python, float32 | 15.3 | 23.7 | 79 |
|  | *times as fast as the fastest library* | (5) | 4.50 | 9.27 |
|  | *times as fast as plain Python* | 1.07 | 1.59 | 4.61 |
|  | *the same with float32* | 1.41 | 1.86 | 3.84 |
| WLED's UDP realtime (DNRGB) | **led-protocols** | 10.8 | 12.4 | 16.9 |
|  | plain Python | 11.2 | 18.7 | 70.7 |
|  | **led-protocols, float32** | 11.1 | 12.9 | 21.2 |
|  | plain Python, float32 | 14.9 | 23 | 77.8 |
|  | *times as fast as plain Python* | 1.04 | 1.51 | 4.18 |
|  | *the same with float32* | 1.35 | 1.78 | 3.68 |
| Open Pixel Control | **led-protocols** | 10.5 | 12.2 | 25.1 |
|  | opc.py (2) | (5) | 311 | 2,711 |
|  | openpixelcontrol (C) (2) |  | 24.8 | (5) |
|  | plain Python | 11.1 | 13.3 | 26 |
|  | **led-protocols, float32** | 10.7 | 12.9 | 30.3 |
|  | plain Python, float32 | 15 | 17.6 | 32.9 |
|  | *times as fast as the fastest library* | (2) | (2) | (2) |
|  | *times as fast as plain Python* | 1.06 | 1.08 | 1.04 |
|  | *the same with float32* | 1.40 | 1.36 | 1.09 |
| OSC, one message for each LED | **led-protocols** | 28.2 | 88.8 |  |
|  | python-osc | 1,429 | 7,193 |  |
|  | pyliblo3 | 646 | 3,097 |  |
|  | oscpy | 1,495 | 7,749 |  |
|  | plain Python | 460 | 2,219 |  |
|  | **led-protocols, float32** | 28.2 | 89.4 |  |
|  | plain Python, float32 | 456 | 2,212 |  |
|  | *times as fast as the fastest library* | 22.93 | 34.88 |  |
|  | *times as fast as plain Python* | 16.34 | 24.99 |  |
|  | *the same with float32* | 16.16 | 24.74 |  |
| OSC, one message for all LEDs | **led-protocols** | 11.9 | 18.7 |  |
|  | python-osc | 893 | 4,956 |  |
|  | plain Python | 27 | 34.2 |  |
|  | **led-protocols, float32** | 12.2 | 19.4 |  |
|  | plain Python, float32 | 22.9 | 30.1 |  |
|  | *times as fast as the fastest library* | 74.90 | 264.61 |  |
|  | *times as fast as plain Python* | 2.26 | 1.83 |  |
|  | *the same with float32* | 1.88 | 1.55 |  |

Microseconds for a frame, one right after the other:

| Protocol | Sender | 170 LEDs | 1,000 LEDs | 10,000 LEDs | 50,000 LEDs |
| --- | --- | ---: | ---: | ---: | ---: |
| sACN (E1.31) | **led-protocols** | 2.33 | 2.92 | 7.73 |  |
|  | **led-protocols with sync** | 4.1 | 4.74 | 9.5 | 37.8 |
|  | sacn | 54.2 | 282 | 2,711 | 13,525 |
|  | PyArtNet | 159 | 937 | 9,426 | 46,695 |
|  | QLC+ | 2.64 | 15.9 | 157 | 783 |
|  | OLA | 2.53 | 15.3 | 150 | 758 |
|  | plain Python | 2.37 | 13.4 | 130 | 650 |
|  | **led-protocols, float32** | 2.4 | 3.23 | 12 | 52.9 |
|  | plain Python, float32 | 2.89 | 14.1 | 133 | 661 |
|  | *times as fast as the fastest library* | 1.09 / 1.08 | 5.25 / 3.38 | 19.45 / 6.13 |  |
|  | *times as fast as plain Python* | 1.02 / 1.00 | 4.57 / 2.94 | 16.77 / 5.30 |  |
|  | *the same with float32* | 1.20 / 1.21 | 4.37 / 2.89 | 11.11 / 4.54 | 12.50 / 4.72 |
| Art-Net | **led-protocols** | 2.3 | 2.86 | 6.03 |  |
|  | stupidArtnet | 3.2 | 18.2 | 179 | 894 |
|  | PyArtNet | 160 | 936 | 9,366 | 46,241 |
|  | QLC+ | 2.72 | 16.3 |  | 819 |
|  | plain Python | 2.35 | 13.4 | 129 | 650 |
|  | **led-protocols, float32** | 2.36 | 3.17 | 10.2 | 55.1 |
|  | plain Python, float32 | 2.9 | 14.1 | 133 | 657 |
|  | *times as fast as the fastest library* | 1.18 / 1.19 | 5.71 / 3.66 | (4) |  |
|  | *times as fast as plain Python* | 1.02 / 1.03 | 4.68 / 2.99 | 21.45 / 5.66 |  |
|  | *the same with float32* | 1.23 / 1.22 | 4.44 / 2.93 | 13.02 / 4.87 | 11.92 / 4.66 |
| DDP | **led-protocols** | 2.27 | 2.71 | 4.8 |  |
|  | aioddp | 8.4 | 16.8 | 91 | 427 |
|  | plain Python | 2.34 | 7.01 | 49.4 | 248 |
|  | **led-protocols, float32** | 2.33 | 3.01 | 8.82 | 40.2 |
|  | plain Python, float32 | 2.9 | 7.8 | 51.8 | 259 |
|  | *times as fast as the fastest library* | 3.70 / 3.68 | 6.21 / 4.66 | 18.95 / 8.91 |  |
|  | *times as fast as plain Python* | 1.03 / 1.03 | 2.59 / 1.95 | 10.29 / 4.82 |  |
|  | *the same with float32* | 1.25 / 1.23 | 2.59 / 1.98 | 5.88 / 3.64 | 6.44 / 3.69 |
| WLED's UDP realtime (DNRGB) | **led-protocols** | 2.31 | 2.77 | 5.31 | 25.6 |
|  | plain Python | 2.3 | 6.86 | 48.7 | 241 |
|  | **led-protocols, float32** | 2.37 | 3.03 | 9.05 | 40.5 |
|  | plain Python, float32 | 2.83 | 7.65 | 51.1 | 254 |
|  | *times as fast as plain Python* | 1.00 / 1.00 | 2.48 / 1.84 | 9.16 / 4.48 | 9.40 / 4.56 |
|  | *the same with float32* | 1.19 / 1.20 | 2.52 / 1.92 | 5.65 / 3.52 | 6.26 / 3.57 |
| Open Pixel Control | **led-protocols** | 2.25 | 3.18 | 12.6 |  |
|  | opc.py (2) | 47.2 | 250 | 2,617 |  |
|  | openpixelcontrol (C) (2) |  | 8.63 | 12 |  |
|  | plain Python | 2.31 | 3.33 | 12.9 |  |
|  | **led-protocols, float32** | 2.31 | 3.47 | 16.5 |  |
|  | plain Python, float32 | 2.84 | 4.09 | 15.8 |  |
|  | *times as fast as the fastest library* | (2) | (2) | (2) |  |
|  | *times as fast as plain Python* | 1.03 / 1.03 | 1.05 / 1.05 | 1.03 / 1.03 |  |
|  | *the same with float32* | 1.23 / 1.23 | 1.18 / 1.18 | 0.96 / 0.95 |  |
| OSC, one message for each LED | **led-protocols** | 13.5 | 62.1 |  |  |
|  | python-osc | 1,244 | 7,293 |  |  |
|  | pyliblo3 | 504 | 2,940 |  |  |
|  | oscpy | 1,327 | 7,767 |  |  |
|  | plain Python | 357 | 2,077 |  |  |
|  | **led-protocols, float32** | 13.6 | 62.6 |  |  |
|  | plain Python, float32 | 354 | 2,075 |  |  |
|  | *times as fast as the fastest library* | 37.46 / 8.19 | 47.32 / 8.51 |  |  |
|  | *times as fast as plain Python* | 26.52 / 5.78 | 33.44 / 6.00 |  |  |
|  | *the same with float32* | 26.11 / 5.79 | 33.15 / 6.00 |  |  |
| OSC, one message for all LEDs | **led-protocols** | 2.92 | 8.08 |  |  |
|  | python-osc | 731 | 5,006 |  |  |
|  | plain Python | 5.48 | 11 |  |  |
|  | **led-protocols, float32** | 2.99 | 8.37 |  |  |
|  | plain Python, float32 | 4.66 | 9.98 |  |  |
|  | *times as fast as the fastest library* | 250.51 / 253.63 | 619.51 / 614.32 |  |  |
|  | *times as fast as plain Python* | 1.88 / 1.86 | 1.37 / 1.36 |  |  |
|  | *the same with float32* | 1.56 / 1.57 | 1.19 / 1.20 |  |  |

### sACN (E1.31)

One call at 60 frames a second:

| LEDs | Sender | Sending, µs | Slowest of a hundred, µs | Times as fast as the fastest library | Times as fast as plain Python |
| ---: | --- | ---: | ---: | ---: | ---: |
| 170 | OLA | 10.8 (10.2 to 11.7) | 28.6 |  |  |
| 170 | **led-protocols** | 11.2 (10.6 to 12.4) | 36.4 | 0.96 | 1.02 |
| 170 | plain Python | 11.4 (10.7 to 12) | 30.6 |  |  |
| 170 | **led-protocols, float32** | 11.6 (11 to 14.1) | 35.1 |  | 1.33 |
| 170 | QLC+ | 11.9 (11.2 to 12.2) | 33.9 |  |  |
| 170 | **led-protocols with sync** | 14.1 (13.4 to 16.2) | 34.4 | 0.77 | 0.81 |
| 170 | plain Python, float32 | 15.4 (14.5 to 16) | 40.3 |  |  |
| 170 | sacn | 99.6 (96.7 to 104) | 151 |  |  |
| 170 | PyArtNet | 211 (208 to 221) | 264 |  |  |
| 1,000 | **led-protocols** | 13.2 (12.5 to 15.3) | 36.5 | 2.10 | 2.04 |
| 1,000 | **led-protocols, float32** | 13.6 (12.9 to 14.2) | 39.6 |  | 2.30 |
| 1,000 | **led-protocols with sync** | 16.2 (15.5 to 16.6) | 35.2 | 1.71 | 1.65 |
| 1,000 | plain Python | 26.8 (25.8 to 27.1) | 48.4 |  |  |
| 1,000 | OLA | 27.7 (26.6 to 28.1) | 40.5 |  |  |
| 1,000 | QLC+ | 29.4 (28.2 to 30.2) | 50.8 |  |  |
| 1,000 | plain Python, float32 | 31.2 (30 to 33.7) | 58.9 |  |  |
| 1,000 | sacn | 383 (378 to 394) | 438 |  |  |
| 1,000 | PyArtNet | 1,104 (1,049 to 1,140) | 1,181 |  |  |
| 10,000 | **led-protocols** | 21.2 (20.4 to 24.4) | 52.9 | 9.20 | 8.07 |
| 10,000 | **led-protocols with sync** | 24.5 (23.5 to 26.2) | 56.8 | 7.99 | 7.01 |
| 10,000 | **led-protocols, float32** | 26.2 (25.1 to 33.6) | 64.7 |  | 6.79 |
| 10,000 | plain Python | 171 (167 to 178) | 202 |  |  |
| 10,000 | plain Python, float32 | 178 (173 to 187) | 221 |  |  |
| 10,000 | OLA | 195 (191 to 203) | 233 |  |  |
| 10,000 | QLC+ | 204 (199 to 207) | 233 |  |  |
| 10,000 | sacn | 2,880 (2,816 to 2,940) | 3,058 |  |  |
| 10,000 | PyArtNet | 9,136 (9,061 to 9,312) | 9,493 |  |  |

As fast as it goes:

| LEDs | Sender | Making, µs | Sending, µs | Sending without offload, µs | Times as fast as the fastest library, with / without offload | Times as fast as plain Python | Frames a second | CPU, µs | Packets | Bytes |
| ---: | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 170 | **led-protocols** | (3) | 2.33 (2.32 to 2.34) | 2.34 (2.32 to 2.34) | 1.09 / 1.08 | 1.02 / 1.00 | 429,667 | 2.35 | 1 | 638 |
| 170 | plain Python | 0.294 (0.29 to 0.295) | 2.37 (2.35 to 2.38) | 2.34 (2.33 to 2.35) |  |  | 422,648 | 2.42 | 1 | 636 |
| 170 | **led-protocols, float32** | 0.339 (0.334 to 0.341) | 2.4 (2.38 to 2.41) | 2.4 (2.38 to 2.41) |  | 1.20 / 1.21 | 416,062 | 2.43 | 1 | 638 |
| 170 | OLA | 0.169 (0.168 to 0.17) | 2.53 (2.52 to 2.54) | 2.53 (2.52 to 2.54) |  |  | 395,008 | 2.59 | 1 | 636 |
| 170 | QLC+ | 0.0961 (0.0947 to 0.0972) | 2.64 (2.62 to 2.66) | 2.63 (2.62 to 2.65) |  |  | 379,328 | 2.69 | 1 | 638 |
| 170 | plain Python, float32 | 0.789 (0.784 to 0.795) | 2.89 (2.88 to 2.9) | 2.89 (2.88 to 2.91) |  |  | 346,237 | 2.99 | 1 | 636 |
| 170 | **led-protocols with sync** | 0.293 (0.286 to 0.3) | 4.1 (4.09 to 4.13) | 4.11 (4.09 to 4.14) | 0.62 / 0.62 | 0.58 / 0.57 | 243,721 | 4.16 | 2 | 687 |
| 170 | sacn | 47.5 (47.2 to 47.9) | 54.2 (53.7 to 54.5) | 53.9 (53.5 to 54.2) |  |  | 18,450 | 55.5 | 2 | 687 |
| 170 | PyArtNet | 157 (156 to 158) | 159 (158 to 160) | 159 (159 to 160) |  |  | 6,296 | 165 | 1 | 636 |
| 1,000 | **led-protocols** | 0.373 (0.367 to 0.377) | 2.92 (2.91 to 2.94) | 4.54 (4.53 to 4.56) | 5.25 / 3.38 | 4.57 / 2.94 | 342,140 | 2.95 | 6 | 3,828 |
| 1,000 | **led-protocols, float32** | 0.715 (0.709 to 0.721) | 3.23 (3.22 to 3.25) | 4.9 (4.88 to 5.02) |  | 4.37 / 2.89 | 309,136 | 3.25 | 6 | 3,828 |
| 1,000 | **led-protocols with sync** | 0.383 (0.38 to 0.391) | 4.74 (4.7 to 4.76) | 6.38 (6.35 to 6.41) | 3.24 / 2.41 | 2.82 / 2.09 | 211,185 | 4.8 | 7 | 3,877 |
| 1,000 | plain Python | 1.11 (1.09 to 1.13) | 13.4 (13.3 to 13.4) | 13.3 (13.3 to 13.4) |  |  | 74,871 | 13.6 | 6 | 3,756 |
| 1,000 | plain Python, float32 | 1.96 (1.93 to 1.98) | 14.1 (14.1 to 14.2) | 14.2 (14.1 to 14.3) |  |  | 70,689 | 14.4 | 6 | 3,756 |
| 1,000 | OLA | 1.05 (1.03 to 1.07) | 15.3 (15.3 to 15.4) | 15.3 (15.3 to 15.4) |  |  | 65,214 | 15.8 | 6 | 3,756 |
| 1,000 | QLC+ | 0.587 (0.583 to 0.59) | 15.9 (15.8 to 16) | 15.8 (15.8 to 15.9) |  |  | 62,857 | 16.4 | 6 | 3,828 |
| 1,000 | sacn | 261 (259 to 261) | 282 (281 to 283) | 281 (281 to 283) |  |  | 3,542 | 290 | 7 | 3,877 |
| 1,000 | PyArtNet | 918 (911 to 928) | 937 (927 to 950) | 940 (929 to 990) |  |  | 1,067 | 964 | 6 | 3,756 |
| 10,000 | **led-protocols** | 1.72 (1.71 to 1.73) | 7.73 (7.63 to 7.81) | 24.5 (24.3 to 24.7) | 19.45 / 6.13 | 16.77 / 5.30 | 129,323 | 7.83 | 59 | 37,642 |
| 10,000 | **led-protocols with sync** | 1.75 (1.73 to 1.77) | 9.5 (9.38 to 9.7) | 26.4 (26.3 to 26.6) | 15.82 / 5.68 | 13.65 / 4.90 | 105,216 | 9.69 | 60 | 37,691 |
| 10,000 | **led-protocols, float32** | 5.11 (5.1 to 5.16) | 12 (11.8 to 12.1) | 29.1 (28.6 to 29.3) |  | 11.11 / 4.54 | 83,608 | 12.2 | 59 | 37,642 |
| 10,000 | plain Python | 9.14 (9.05 to 9.19) | 130 (129 to 130) | 130 (129 to 130) |  |  | 7,711 | 134 | 59 | 37,434 |
| 10,000 | plain Python, float32 | 11.7 (11.6 to 11.9) | 133 (131 to 134) | 132 (132 to 133) |  |  | 7,524 | 136 | 59 | 37,434 |
| 10,000 | OLA | 10.7 (10.4 to 10.8) | 150 (150 to 152) | 150 (149 to 151) |  |  | 6,650 | 157 | 59 | 37,434 |
| 10,000 | QLC+ | (3) | 157 (156 to 158) | 156 (155 to 157) |  |  | 6,358 | 160 | 59 | 37,642 |
| 10,000 | sacn | 2,551 (2,545 to 2,557) | 2,711 (2,706 to 2,747) | 2,725 (2,718 to 2,751) |  |  | 369 | 2,790 | 60 | 37,691 |
| 10,000 | PyArtNet | 9,230 (9,176 to 9,305) | 9,426 (9,363 to 9,464) | 9,355 (9,340 to 9,404) |  |  | 106 | 9,694 | 59 | 37,434 |
| 50,000 | **led-protocols with sync** | 8.56 (8.53 to 8.59) | 37.8 (37.5 to 43) | 124 (123 to 128) | 20.07 / 6.11 | 17.20 / 5.24 | 26,470 | 40 | 296 | 188,259 |
| 50,000 | **led-protocols, float32** | 25.4 (25.3 to 25.6) | 52.9 (52.8 to 53.8) | 139 (138 to 141) |  | 12.50 / 4.72 | 18,900 | 56.3 | 295 | 188,210 |
| 50,000 | plain Python | 47.9 (47.1 to 48.2) | 650 (646 to 657) | 650 (647 to 653) |  |  | 1,539 | 661 | 295 | 187,170 |
| 50,000 | plain Python, float32 | 55.7 (55 to 56.1) | 661 (659 to 669) | 658 (654 to 661) |  |  | 1,512 | 684 | 295 | 187,170 |
| 50,000 | OLA | 59.7 (59 to 60.6) | 758 (753 to 763) | 757 (755 to 761) |  |  | 1,319 | 770 | 295 | 187,170 |
| 50,000 | QLC+ | 29.3 (29 to 29.6) | 783 (780 to 787) | 777 (775 to 790) |  |  | 1,277 | 798 | 295 | 188,210 |
| 50,000 | sacn | 12,706 (12,669 to 12,800) | 13,525 (13,480 to 13,631) | 13,506 (13,451 to 13,535) |  |  | 74 | 13,764 | 296 | 188,259 |
| 50,000 | PyArtNet | 45,823 (45,490 to 45,926) | 46,695 (46,223 to 46,829) | 46,560 (46,343 to 46,922) |  |  | 21 | 46,733 | 295 | 187,170 |

At 60 frames a second, in milliseconds:

| LEDs | Sender | Between frames: median | p99 | maximum | First to last packet: median | p99 | maximum | Frames arrived whole |
| ---: | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 1,000 | **led-protocols** | 16.667 | 16.680 | 17.564 | 0.014 | 0.019 | 0.042 | 100% |
| 1,000 | **led-protocols with sync** | 16.667 | 16.679 | 16.715 | 0.016 | 0.021 | 0.051 | 100% |
| 1,000 | sacn | 16.670 | 16.734 | 16.764 | 0.047 | 0.060 | 0.071 | 100% |
| 1,000 | PyArtNet | 16.676 | 16.755 | 16.790 | 0.026 | 0.033 | 0.056 | 100% |
| 1,000 | QLC+ | 16.667 | 16.691 | 16.707 | 0.021 | 0.027 | 0.035 | 100% |
| 1,000 | OLA | 16.667 | 16.688 | 18.163 | 0.020 | 0.026 | 0.038 | 100% |
| 1,000 | plain Python | 16.667 | 16.679 | 16.699 | 0.020 | 0.026 | 0.035 | 100% |
| 10,000 | **led-protocols** | 16.666 | 16.683 | 16.693 | 0.124 | 0.140 | 0.146 | 100% |
| 10,000 | **led-protocols with sync** | 16.667 | 16.682 | 16.714 | 0.114 | 0.143 | 0.191 | 100% |
| 10,000 | sacn | 16.673 | 16.785 | 17.038 | 0.445 | 0.490 | 0.589 | 100% |
| 10,000 | PyArtNet | 16.668 | 16.833 | 18.358 | 0.279 | 0.308 | 0.333 | 100% |
| 10,000 | QLC+ | 16.666 | 16.689 | 16.723 | 0.204 | 0.249 | 0.280 | 100% |
| 10,000 | OLA | 16.666 | 16.688 | 16.743 | 0.208 | 0.248 | 0.280 | 100% |
| 10,000 | plain Python | 16.667 | 16.679 | 16.703 | 0.179 | 0.223 | 0.233 | 100% |

What a light of 1,000 LEDs shows of it:

| Network | Sender | Frames shown whole | Time with two frames mixed | LEDs wrong at the end | Last picture right after |
| --- | --- | ---: | ---: | ---: | ---: |
| none | **led-protocols** | 100% | 0% | 0 | 0 ms |
| none | **led-protocols with sync** | 100% | 0% | 0 | 0 ms |
| none | sacn | 100% | 0.90% | 0 | 1 ms |
| none | PyArtNet | 100% | 1.06% | 0 | 15 ms |
| none | QLC+ | 100% | 0% | 0 | 0 ms |
| none | OLA | 100% | 0% | 0 | 0 ms |
| none | plain Python | 100% | 0% | 0 | 0 ms |
| 1 % loss | **led-protocols** | 92.44% | 5.57% | 0 | 17 ms |
| 1 % loss | **led-protocols with sync** | 92.78% | 5.27% | 0 | 0 ms |
| 1 % loss | sacn | 92.44% | 7.50% | 0 | 27 ms |
| 1 % loss | PyArtNet | 92.44% | 6.44% | 0 | 27 ms |
| 1 % loss | QLC+ | 92.44% | 5.57% | 0 | 17 ms |
| 1 % loss | OLA | 92.44% | 5.57% | 0 | 17 ms |
| 1 % loss | plain Python | 92.44% | 5.57% | 0 | 17 ms |
| 0 to 10 ms delay | **led-protocols** | 61.78% | 30.94% | 0 | 11 ms |
| 0 to 10 ms delay | **led-protocols with sync** | 61.11% | 31.43% | 0 | 11 ms |
| 0 to 10 ms delay | sacn | 61.44% | 30.98% | 0 | 12 ms |
| 0 to 10 ms delay | PyArtNet | 61.11% | 31.38% | 0 | 12 ms |
| 0 to 10 ms delay | QLC+ | 61.22% | 31.14% | 0 | 12 ms |
| 0 to 10 ms delay | OLA | 61.56% | 31.06% | 0 | 11 ms |
| 0 to 10 ms delay | plain Python | 61.56% | 31.06% | 0 | 11 ms |

### Art-Net

One call at 60 frames a second:

| LEDs | Sender | Sending, µs | Slowest of a hundred, µs | Times as fast as the fastest library | Times as fast as plain Python |
| ---: | --- | ---: | ---: | ---: | ---: |
| 170 | **led-protocols** | 10.9 (10.4 to 11.3) | 22.3 | 1.12 | 1.04 |
| 170 | **led-protocols, float32** | 11.1 (10.5 to 11.3) | 28.1 |  | (5) |
| 170 | plain Python | 11.4 (10.8 to 11.6) | 29.2 |  |  |
| 170 | QLC+ | 12.3 (11.5 to 13.4) | 31.1 |  |  |
| 170 | plain Python, float32 | (5) | (5) |  |  |
| 170 | stupidArtnet | 16.2 (15.4 to 20.1) | 47.5 |  |  |
| 170 | PyArtNet | 208 (202 to 210) | 251 |  |  |
| 1,000 | **led-protocols** | 12.9 (12.2 to 13.2) | 30.2 | (5) | 2.08 |
| 1,000 | **led-protocols, float32** | 13.3 (12.6 to 14.9) | 37.8 |  | 2.33 |
| 1,000 | plain Python | 26.8 (25.8 to 28.8) | 50.9 |  |  |
| 1,000 | plain Python, float32 | 30.9 (29.7 to 31.6) | 49.9 |  |  |
| 1,000 | QLC+ | (5) | (5) |  |  |
| 1,000 | stupidArtnet | 38.1 (36.7 to 41.3) | 69.7 |  |  |
| 1,000 | PyArtNet | 1,100 (1,043 to 1,142) | 1,190 |  |  |
| 10,000 | **led-protocols** | 17.6 (16.9 to 19) | 47.3 | (4) | 9.76 |
| 10,000 | **led-protocols, float32** | 22.5 (21.6 to 24.1) | 50.6 |  | 7.90 |
| 10,000 | plain Python | 172 (170 to 177) | 211 |  |  |
| 10,000 | plain Python, float32 | 178 (172 to 188) | 214 |  |  |
| 10,000 | stupidArtnet | 237 (231 to 243) | 281 |  |  |
| 10,000 | PyArtNet | 9,058 (8,984 to 9,216) | 9,425 |  |  |

As fast as it goes:

| LEDs | Sender | Making, µs | Sending, µs | Sending without offload, µs | Times as fast as the fastest library, with / without offload | Times as fast as plain Python | Frames a second | CPU, µs | Packets | Bytes |
| ---: | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 170 | **led-protocols** | 0.273 (0.266 to 0.275) | 2.3 (2.28 to 2.31) | 2.29 (2.28 to 2.31) | 1.18 / 1.19 | 1.02 / 1.03 | 435,039 | 2.34 | 1 | 528 |
| 170 | plain Python | 0.284 (0.282 to 0.286) | 2.35 (2.34 to 2.37) | 2.35 (2.34 to 2.37) |  |  | 425,661 | 2.43 | 1 | 528 |
| 170 | **led-protocols, float32** | 0.326 (0.323 to 0.333) | 2.36 (2.34 to 2.37) | 2.37 (2.35 to 2.38) |  | 1.23 / 1.22 | 423,621 | 2.39 | 1 | 528 |
| 170 | QLC+ | 0.144 (0.143 to 0.144) | 2.72 (2.71 to 2.73) | 2.73 (2.71 to 2.73) |  |  | 367,576 | 2.78 | 1 | 530 |
| 170 | plain Python, float32 | 0.788 (0.786 to 0.796) | 2.9 (2.89 to 2.91) | 2.89 (2.88 to 2.9) |  |  | 344,949 | 2.98 | 1 | 528 |
| 170 | stupidArtnet | 0.574 (0.572 to 0.58) | 3.2 (3.19 to 3.21) | 3.2 (3.19 to 3.22) |  |  | 312,599 | 3.29 | 1 | 528 |
| 170 | PyArtNet | 157 (156 to 158) | 160 (160 to 161) | 160 (159 to 161) |  |  | 6,231 | 167 | 1 | 528 |
| 1,000 | **led-protocols** | (3) | 2.86 (2.85 to 2.87) | 4.49 (4.47 to 4.5) | 5.71 / 3.66 | 4.68 / 2.99 | 349,934 | 2.91 | 6 | 3,168 |
| 1,000 | **led-protocols, float32** | 0.703 (0.694 to 0.712) | 3.17 (3.16 to 3.18) | 4.8 (4.79 to 4.83) |  | 4.44 / 2.93 | 315,780 | 3.2 | 6 | 3,168 |
| 1,000 | plain Python | 1.07 (1.06 to 1.08) | 13.4 (13.3 to 13.4) | 13.4 (13.3 to 13.5) |  |  | 74,851 | 13.7 | 6 | 3,108 |
| 1,000 | plain Python, float32 | 1.85 (1.83 to 1.87) | 14.1 (14 to 14.1) | 14.1 (14 to 14.1) |  |  | 71,070 | 14.5 | 6 | 3,108 |
| 1,000 | QLC+ | 0.933 (0.928 to 0.938) | 16.3 (16.3 to 16.4) | 16.4 (16.3 to 16.6) |  |  | 61,270 | 16.7 | 6 | 3,180 |
| 1,000 | stupidArtnet | 2.78 (2.75 to 2.8) | 18.2 (18.2 to 18.3) | 18.3 (18.2 to 18.4) |  |  | 54,831 | 18.8 | 6 | 3,108 |
| 1,000 | PyArtNet | 918 (911 to 930) | 936 (929 to 951) | 933 (927 to 936) |  |  | 1,069 | 962 | 6 | 3,108 |
| 10,000 | **led-protocols** | 1.64 (1.62 to 1.67) | 6.03 (5.97 to 6.08) | 22.9 (22.8 to 23) | (4) | 21.45 / 5.66 | 165,760 | 6.09 | 59 | 31,152 |
| 10,000 | **led-protocols, float32** | 5.14 (5.09 to 5.21) | 10.2 (10.1 to 10.2) | 27.4 (27.3 to 27.5) |  | 13.02 / 4.87 | 97,979 | 10.3 | 59 | 31,152 |
| 10,000 | plain Python | 9.22 (9.11 to 9.47) | 129 (129 to 130) | 130 (129 to 130) |  |  | 7,729 | 133 | 59 | 31,062 |
| 10,000 | plain Python, float32 | 12 (11.8 to 12.2) | 133 (132 to 134) | 133 (132 to 134) |  |  | 7,527 | 136 | 59 | 31,062 |
| 10,000 | stupidArtnet | 25.4 (25.2 to 25.5) | 179 (178 to 179) | 180 (180 to 181) |  |  | 5,599 | 183 | 59 | 31,062 |
| 10,000 | PyArtNet | 9,223 (9,169 to 9,274) | 9,366 (9,315 to 9,423) | 9,356 (9,294 to 9,454) |  |  | 107 | 9,584 | 59 | 31,062 |
| 50,000 | **led-protocols, float32** | 25.7 (25.6 to 25.7) | 55.1 (54.6 to 56.1) | 142 (136 to 143) |  | 11.92 / 4.66 | 18,148 | 55.3 | 295 | 155,760 |
| 50,000 | plain Python | 45.8 (45 to 46.6) | 650 (646 to 653) | 643 (641 to 647) |  |  | 1,538 | 667 | 295 | 155,310 |
| 50,000 | plain Python, float32 | 56.4 (55.7 to 56.7) | 657 (654 to 663) | 659 (655 to 667) |  |  | 1,522 | 677 | 295 | 155,310 |
| 50,000 | QLC+ | 52 (51.4 to 52.7) | 819 (810 to 823) | 816 (812 to 819) |  |  | 1,221 | 828 | 295 | 156,350 |
| 50,000 | stupidArtnet | 129 (128 to 130) | 894 (891 to 896) | 892 (889 to 897) |  |  | 1,119 | 894 | 295 | 155,310 |
| 50,000 | PyArtNet | 45,610 (45,447 to 45,994) | 46,241 (46,199 to 46,347) | 46,134 (45,981 to 46,588) |  |  | 22 | 46,472 | 295 | 155,310 |

At 60 frames a second, in milliseconds:

| LEDs | Sender | Between frames: median | p99 | maximum | First to last packet: median | p99 | maximum | Frames arrived whole |
| ---: | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 1,000 | **led-protocols** | 16.666 | 16.681 | 16.705 | 0.013 | 0.018 | 0.022 | 100% |
| 1,000 | stupidArtnet | 16.667 | 16.683 | 16.706 | 0.025 | 0.033 | 0.059 | 100% |
| 1,000 | PyArtNet | 16.666 | 16.756 | 16.817 | 0.023 | 0.030 | 0.052 | 100% |
| 1,000 | QLC+ | 16.666 | 16.689 | 16.730 | 0.023 | 0.029 | 0.035 | 100% |
| 1,000 | plain Python | 16.666 | 16.679 | 16.688 | 0.020 | 0.025 | 0.037 | 100% |
| 10,000 | **led-protocols** | 16.666 | 16.680 | 16.694 | 0.120 | 0.151 | 0.187 | 100% |
| 10,000 | stupidArtnet | 16.666 | 16.685 | 16.698 | 0.241 | 0.300 | 0.332 | 100% |
| 10,000 | PyArtNet | 16.670 | 16.807 | 16.906 | 0.256 | 0.273 | 0.298 | 100% |
| 10,000 | plain Python | 16.667 | 16.680 | 16.695 | 0.187 | 0.229 | 0.259 | 100% |

What a light of 1,000 LEDs shows of it:

| Network | Sender | Frames shown whole | Time with two frames mixed | LEDs wrong at the end | Last picture right after |
| --- | --- | ---: | ---: | ---: | ---: |
| none | **led-protocols** | 100% | 0% | 0 | 0 ms |
| none | stupidArtnet | 100% | 0% | 0 | 0 ms |
| none | PyArtNet | 100% | 0.82% | 0 | 13 ms |
| none | QLC+ | 100% | 0% | 0 | 0 ms |
| none | plain Python | 100% | 0% | 0 | 0 ms |
| 1 % loss | **led-protocols** | 92.44% | 5.57% | 0 | 17 ms |
| 1 % loss | stupidArtnet | 92.44% | 5.57% | 0 | 17 ms |
| 1 % loss | PyArtNet | 92.44% | 6.14% | 0 | 17 ms |
| 1 % loss | QLC+ | 92.44% | 5.57% | 0 | 17 ms |
| 1 % loss | plain Python | 92.44% | 5.57% | 0 | 17 ms |
| 0 to 10 ms delay | **led-protocols** | 61.33% | 31.06% | 0 | 12 ms |
| 0 to 10 ms delay | stupidArtnet | 61.56% | 31.06% | 0 | 11 ms |
| 0 to 10 ms delay | PyArtNet | 61.11% | 31.38% | 0 | 12 ms |
| 0 to 10 ms delay | QLC+ | 61.44% | 30.98% | 0 | 12 ms |
| 0 to 10 ms delay | plain Python | 61.56% | 31.06% | 0 | 11 ms |

### DDP

One call at 60 frames a second:

| LEDs | Sender | Sending, µs | Slowest of a hundred, µs | Times as fast as the fastest library | Times as fast as plain Python |
| ---: | --- | ---: | ---: | ---: | ---: |
| 170 | **led-protocols** | 10.6 (10 to 10.9) | 26 | (5) | 1.07 |
| 170 | **led-protocols, float32** | 10.8 (10.3 to 11.5) | 32.4 |  | 1.41 |
| 170 | plain Python | 11.3 (10.7 to 11.5) | 33.1 |  |  |
| 170 | plain Python, float32 | 15.3 (14.5 to 15.8) | 40.8 |  |  |
| 170 | aioddp | (5) | (5) |  |  |
| 1,000 | **led-protocols** | 12.1 (11.5 to 12.5) | 25.9 | 4.50 | 1.59 |
| 1,000 | **led-protocols, float32** | 12.8 (12.1 to 13.5) | 36.2 |  | 1.86 |
| 1,000 | plain Python | 19.3 (18.4 to 20.1) | 40.8 |  |  |
| 1,000 | plain Python, float32 | 23.7 (22.6 to 24) | 48.7 |  |  |
| 1,000 | aioddp | 54.4 (52.1 to 63.4) | 115 |  |  |
| 10,000 | **led-protocols** | 15.6 (15 to 16.7) | 41.7 | 9.27 | 4.61 |
| 10,000 | **led-protocols, float32** | 20.6 (19.8 to 21.6) | 53.3 |  | 3.84 |
| 10,000 | plain Python | 72.1 (70.1 to 75.1) | 102 |  |  |
| 10,000 | plain Python, float32 | 79 (76.5 to 82) | 102 |  |  |
| 10,000 | aioddp | 145 (141 to 155) | 211 |  |  |

As fast as it goes:

| LEDs | Sender | Making, µs | Sending, µs | Sending without offload, µs | Times as fast as the fastest library, with / without offload | Times as fast as plain Python | Frames a second | CPU, µs | Packets | Bytes |
| ---: | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 170 | **led-protocols** | 0.236 (0.233 to 0.243) | 2.27 (2.26 to 2.28) | 2.28 (2.27 to 2.3) | 3.70 / 3.68 | 1.03 / 1.03 | 440,621 | 2.31 | 1 | 520 |
| 170 | **led-protocols, float32** | 0.297 (0.289 to 0.301) | 2.33 (2.32 to 2.34) | 2.34 (2.33 to 2.35) |  | 1.25 / 1.23 | 429,406 | 2.35 | 1 | 520 |
| 170 | plain Python | 0.286 (0.284 to 0.289) | 2.34 (2.33 to 2.34) | 2.34 (2.34 to 2.35) |  |  | 427,732 | 2.4 | 1 | 520 |
| 170 | plain Python, float32 | 0.779 (0.773 to 0.784) | 2.9 (2.89 to 2.92) | 2.89 (2.88 to 2.91) |  |  | 344,371 | 3 | 1 | 520 |
| 170 | aioddp | 5.48 (5.47 to 5.51) | 8.4 (8.34 to 8.49) | 8.39 (8.36 to 8.47) |  |  | 119,022 | 8.56 | 1 | 520 |
| 1,000 | **led-protocols** | 0.313 (0.307 to 0.316) | 2.71 (2.69 to 2.72) | 3.61 (3.6 to 3.62) | 6.21 / 4.66 | 2.59 / 1.95 | 369,395 | 2.73 | 3 | 3,030 |
| 1,000 | **led-protocols, float32** | 0.63 (0.624 to 0.638) | 3.01 (3 to 3.02) | 3.94 (3.93 to 3.97) |  | 2.59 / 1.98 | 331,850 | 3.07 | 3 | 3,030 |
| 1,000 | plain Python | 0.857 (0.851 to 0.869) | 7.01 (7 to 7.04) | 7.02 (7 to 7.03) |  |  | 142,590 | 7.13 | 3 | 3,030 |
| 1,000 | plain Python, float32 | 1.57 (1.56 to 1.6) | 7.8 (7.76 to 7.83) | 7.79 (7.76 to 7.82) |  |  | 128,172 | 8.1 | 3 | 3,030 |
| 1,000 | aioddp | 8.78 (8.7 to 8.85) | 16.8 (16.7 to 17) | 16.8 (16.8 to 16.9) |  |  | 59,525 | 17.1 | 3 | 3,030 |
| 10,000 | **led-protocols** | 1.34 (1.33 to 1.35) | 4.8 (4.76 to 4.92) | 10.2 (10.2 to 10.3) | 18.95 / 8.91 | 10.29 / 4.82 | 208,257 | 4.89 | 21 | 30,210 |
| 10,000 | **led-protocols, float32** | 4.7 (4.65 to 4.77) | 8.82 (8.61 to 8.97) | 14.2 (14 to 14.3) |  | 5.88 / 3.64 | 113,377 | 9.01 | 21 | 30,210 |
| 10,000 | plain Python | 5.76 (5.69 to 5.85) | 49.4 (49.4 to 49.6) | 49.3 (49.1 to 49.5) |  |  | 20,231 | 50.9 | 21 | 30,210 |
| 10,000 | plain Python, float32 | 8.21 (8.1 to 8.24) | 51.8 (51.7 to 52) | 51.8 (51.6 to 52) |  |  | 19,289 | 53.2 | 21 | 30,210 |
| 10,000 | aioddp | 37.6 (37.4 to 37.8) | 91 (90.5 to 91.3) | 91.1 (90.8 to 91.6) |  |  | 10,991 | 91.8 | 21 | 30,210 |
| 50,000 | **led-protocols, float32** | 23.1 (23.1 to 23.2) | 40.2 (39.9 to 40.4) | 70.1 (70 to 70.5) |  | 6.44 / 3.69 | 24,854 | 40.7 | 105 | 151,050 |
| 50,000 | plain Python | 28.6 (28.3 to 28.8) | 248 (247 to 249) | 250 (248 to 252) |  |  | 4,032 | 256 | 105 | 151,050 |
| 50,000 | plain Python, float32 | 39.2 (39 to 39.4) | 259 (258 to 260) | 259 (258 to 260) |  |  | 3,858 | 268 | 105 | 151,050 |
| 50,000 | aioddp | 169 (168 to 172) | 427 (425 to 431) | 428 (424 to 434) |  |  | 2,340 | 433 | 105 | 151,050 |

At 60 frames a second, in milliseconds:

| LEDs | Sender | Between frames: median | p99 | maximum | First to last packet: median | p99 | maximum | Frames arrived whole |
| ---: | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 1,000 | **led-protocols** | 16.667 | 16.680 | 16.696 | 0.007 | 0.011 | 0.015 | 100% |
| 1,000 | aioddp | 16.666 | 16.707 | 16.969 | 0.011 | 0.014 | 0.026 | 100% |
| 1,000 | plain Python | 16.667 | 16.679 | 16.695 | 0.011 | 0.016 | 0.026 | 100% |
| 10,000 | **led-protocols** | 16.667 | 16.679 | 16.717 | 0.043 | 0.053 | 0.070 | 100% |
| 10,000 | aioddp | 16.666 | 16.713 | 19.268 | 0.071 | 0.089 | 0.114 | 100% |
| 10,000 | plain Python | 16.666 | 16.681 | 16.704 | 0.072 | 0.085 | 0.093 | 100% |
| 50,000 | aioddp | 16.672 | 16.739 | 17.055 | 0.359 | 0.408 | 0.501 | 100% |
| 50,000 | plain Python | 16.666 | 16.680 | 16.874 | 0.343 | 0.421 | 0.556 | 100% |

What a light of 1,000 LEDs shows of it:

| Network | Sender | Frames shown whole | Time with two frames mixed | LEDs wrong at the end | Last picture right after |
| --- | --- | ---: | ---: | ---: | ---: |
| none | **led-protocols** | 100% | 0% | 0 | 0 ms |
| none | aioddp | 100% | 0% | 0 | 0 ms |
| none | plain Python | 100% | 0% | 0 | 0 ms |
| 1 % loss | **led-protocols** | 95.67% | 1.43% | 0 | 0 ms |
| 1 % loss | aioddp | 95.67% | 1.43% | 0 | 0 ms |
| 1 % loss | plain Python | 95.67% | 1.43% | 0 | 0 ms |
| 0 to 10 ms delay | **led-protocols** | 63.67% | 27.79% | 0 | 23 ms |
| 0 to 10 ms delay | aioddp | 64.22% | 27.33% | 0 | 23 ms |
| 0 to 10 ms delay | plain Python | 63.89% | 27.62% | 0 | 23 ms |

### WLED's UDP realtime (DNRGB)

One call at 60 frames a second:

| LEDs | Sender | Sending, µs | Slowest of a hundred, µs | Times as fast as the fastest library | Times as fast as plain Python |
| ---: | --- | ---: | ---: | ---: | ---: |
| 170 | **led-protocols** | 10.8 (10.2 to 11.1) | 31 |  | 1.04 |
| 170 | **led-protocols, float32** | 11.1 (10.4 to 12.8) | 30.8 |  | 1.35 |
| 170 | plain Python | 11.2 (10.5 to 12.1) | 34 |  |  |
| 170 | plain Python, float32 | 14.9 (14.1 to 15.3) | 33.3 |  |  |
| 1,000 | **led-protocols** | 12.4 (11.7 to 14.1) | 33.8 |  | 1.51 |
| 1,000 | **led-protocols, float32** | 12.9 (12.3 to 13.9) | 36.7 |  | 1.78 |
| 1,000 | plain Python | 18.7 (17.9 to 19.2) | 42.9 |  |  |
| 1,000 | plain Python, float32 | 23 (22 to 26.5) | 58.4 |  |  |
| 10,000 | **led-protocols** | 16.9 (16.3 to 18.2) | 43.4 |  | 4.18 |
| 10,000 | **led-protocols, float32** | 21.2 (20.3 to 22.7) | 49.8 |  | 3.68 |
| 10,000 | plain Python | 70.7 (68.5 to 76.9) | 98.9 |  |  |
| 10,000 | plain Python, float32 | 77.8 (75.3 to 82.5) | 117 |  |  |

As fast as it goes:

| LEDs | Sender | Making, µs | Sending, µs | Sending without offload, µs | Times as fast as the fastest library, with / without offload | Times as fast as plain Python | Frames a second | CPU, µs | Packets | Bytes |
| ---: | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 170 | plain Python | 0.246 (0.245 to 0.25) | 2.3 (2.3 to 2.31) | 2.3 (2.29 to 2.3) |  |  | 433,976 | 2.39 | 1 | 514 |
| 170 | **led-protocols** | 0.267 (0.257 to 0.274) | 2.31 (2.3 to 2.33) | 2.3 (2.29 to 2.32) |  | 1.00 / 1.00 | 433,518 | 2.35 | 1 | 514 |
| 170 | **led-protocols, float32** | 0.326 (0.321 to 0.333) | 2.37 (2.36 to 2.39) | 2.4 (2.38 to 2.42) |  | 1.19 / 1.20 | 421,277 | 2.4 | 1 | 514 |
| 170 | plain Python, float32 | 0.73 (0.728 to 0.734) | 2.83 (2.83 to 2.84) | 2.87 (2.85 to 2.88) |  |  | 352,739 | 2.93 | 1 | 514 |
| 1,000 | **led-protocols** | 0.342 (0.34 to 0.351) | 2.77 (2.75 to 2.78) | 3.73 (3.72 to 3.76) |  | 2.48 / 1.84 | 361,443 | 2.8 | 3 | 3,012 |
| 1,000 | **led-protocols, float32** | 0.679 (0.675 to 0.687) | 3.03 (3.03 to 3.05) | 3.99 (3.97 to 3.99) |  | 2.52 / 1.92 | 329,585 | 3.12 | 3 | 3,012 |
| 1,000 | plain Python | 0.743 (0.738 to 0.749) | 6.86 (6.84 to 6.88) | 6.88 (6.85 to 6.94) |  |  | 145,826 | 7 | 3 | 3,012 |
| 1,000 | plain Python, float32 | 1.46 (1.45 to 1.47) | 7.65 (7.6 to 7.7) | 7.64 (7.61 to 7.69) |  |  | 130,688 | 7.96 | 3 | 3,012 |
| 10,000 | **led-protocols** | 1.75 (1.75 to 1.77) | 5.31 (5.28 to 5.38) | 10.9 (10.8 to 11.2) |  | 9.16 / 4.48 | 188,347 | 5.42 | 21 | 30,084 |
| 10,000 | **led-protocols, float32** | 4.91 (4.85 to 4.93) | 9.05 (8.88 to 9.13) | 14.5 (14.4 to 14.7) |  | 5.65 / 3.52 | 110,555 | 9.07 | 21 | 30,084 |
| 10,000 | plain Python | 4.84 (4.81 to 4.89) | 48.7 (48.3 to 48.8) | 48.6 (48.2 to 48.8) |  |  | 20,552 | 49.6 | 21 | 30,084 |
| 10,000 | plain Python, float32 | 7.29 (7.25 to 7.36) | 51.1 (50.9 to 51.3) | 51 (50.7 to 51.3) |  |  | 19,554 | 52.3 | 21 | 30,084 |
| 50,000 | **led-protocols** | 8.14 (8.13 to 8.15) | 25.6 (23.7 to 26.5) | 53.1 (52.6 to 55.9) |  | 9.40 / 4.56 | 39,026 | 25 | 104 | 150,416 |
| 50,000 | **led-protocols, float32** | 23.1 (23 to 23.1) | 40.5 (40.1 to 40.6) | 70.8 (69.6 to 71.1) |  | 6.26 / 3.57 | 24,700 | 41.1 | 104 | 150,416 |
| 50,000 | plain Python | 24.5 (24.2 to 24.6) | 241 (240 to 242) | 242 (241 to 245) |  |  | 4,151 | 249 | 104 | 150,416 |
| 50,000 | plain Python, float32 | 35 (34.9 to 35.5) | 254 (252 to 255) | 253 (252 to 254) |  |  | 3,943 | 264 | 104 | 150,416 |

At 60 frames a second, in milliseconds:

| LEDs | Sender | Between frames: median | p99 | maximum | First to last packet: median | p99 | maximum | Frames arrived whole |
| ---: | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 1,000 | **led-protocols** | 16.667 | 16.678 | 16.689 | 0.006 | 0.010 | 0.012 | 100% |
| 1,000 | plain Python | 16.667 | 16.680 | 16.696 | 0.010 | 0.014 | 0.023 | 100% |
| 10,000 | **led-protocols** | 16.667 | 16.680 | 16.790 | 0.049 | 0.058 | 0.090 | 100% |
| 10,000 | plain Python | 16.666 | 16.680 | 16.682 | 0.076 | 0.084 | 0.092 | 100% |

What a light of 1,000 LEDs shows of it:

| Network | Sender | Frames shown whole | Time with two frames mixed | LEDs wrong at the end | Last picture right after |
| --- | --- | ---: | ---: | ---: | ---: |
| none | **led-protocols** | 100% | 0% | 0 | 0 ms |
| none | plain Python | 100% | 0% | 0 | 0 ms |
| 1 % loss | **led-protocols** | 95.67% | 2.88% | 0 | 0 ms |
| 1 % loss | plain Python | 95.67% | 2.88% | 0 | 0 ms |
| 0 to 10 ms delay | **led-protocols** | 100% | 22.74% | 0 | 8 ms |
| 0 to 10 ms delay | plain Python | 100% | 22.71% | 0 | 8 ms |

### Open Pixel Control

One call at 60 frames a second:

| LEDs | Sender | Sending, µs | Slowest of a hundred, µs | Times as fast as the fastest library | Times as fast as plain Python |
| ---: | --- | ---: | ---: | ---: | ---: |
| 170 | **led-protocols** | 10.5 (9.87 to 10.6) | 24.2 | (2) | 1.06 |
| 170 | **led-protocols, float32** | 10.7 (10.2 to 10.9) | 30.3 |  | 1.40 |
| 170 | plain Python | 11.1 (10.5 to 11.9) | 28.4 |  |  |
| 170 | plain Python, float32 | 15 (14.2 to 15.8) | 44.9 |  |  |
| 170 | opc.py | (5) (2) | (5) |  |  |
| 1,000 | **led-protocols** | 12.2 (11.6 to 13.7) | 29.9 | (2) | 1.08 |
| 1,000 | **led-protocols, float32** | 12.9 (12.3 to 13.6) | 37.7 |  | 1.36 |
| 1,000 | plain Python | 13.3 (12.6 to 14) | 37 |  |  |
| 1,000 | plain Python, float32 | 17.6 (16.7 to 19.7) | 51.4 |  |  |
| 1,000 | openpixelcontrol (C) | 24.8 (23.3 to 27.7) (2) | 46.9 |  |  |
| 1,000 | opc.py | 311 (307 to 320) (2) | 361 |  |  |
| 10,000 | **led-protocols** | 25.1 (24.2 to 26.4) | 59.6 | (2) | 1.04 |
| 10,000 | plain Python | 26 (24.9 to 30.4) | 61.9 |  |  |
| 10,000 | openpixelcontrol (C) | (5) (2) | (5) |  |  |
| 10,000 | **led-protocols, float32** | 30.3 (29.3 to 36.6) | 49.8 |  | 1.09 |
| 10,000 | plain Python, float32 | 32.9 (31.5 to 38.7) | 65.9 |  |  |
| 10,000 | opc.py | 2,711 (2,650 to 2,771) (2) | 2,951 |  |  |

As fast as it goes:

| LEDs | Sender | Making, µs | Sending, µs | Sending without offload, µs | Times as fast as the fastest library, with / without offload | Times as fast as plain Python | Frames a second | CPU, µs | Packets | Bytes |
| ---: | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 170 | **led-protocols** | 0.221 (0.213 to 0.225) | 2.25 (2.24 to 2.26) | 2.24 (2.23 to 2.26) | (2) | 1.03 / 1.03 | 444,654 | 2.28 | 1 | 514 |
| 170 | plain Python | 0.249 (0.244 to 0.254) | 2.31 (2.3 to 2.33) | 2.31 (2.3 to 2.31) |  |  | 432,181 | 2.37 | 1 | 514 |
| 170 | **led-protocols, float32** | 0.279 (0.275 to 0.287) | 2.31 (2.3 to 2.33) | 2.32 (2.31 to 2.32) |  | 1.23 / 1.23 | 432,060 | 2.35 | 1 | 514 |
| 170 | plain Python, float32 | 0.728 (0.725 to 0.73) | 2.84 (2.84 to 2.86) | 2.85 (2.84 to 2.86) |  |  | 351,859 | 2.95 | 1 | 514 |
| 170 | opc.py | 41.8 (41.6 to 42.8) | 47.2 (46.7 to 47.9) (2) | (2) |  |  | 21,167 | 47.4 | 1 | 514 |
| 1,000 | **led-protocols** | 0.266 (0.263 to 0.271) | 3.18 (3.16 to 3.19) | 3.17 (3.16 to 3.18) | (2) | 1.05 / 1.05 | 314,644 | 3.21 | 1 | 3,004 |
| 1,000 | plain Python | 0.346 (0.342 to 0.35) | 3.33 (3.3 to 3.35) | 3.32 (3.32 to 3.34) |  |  | 300,315 | 3.38 | 1 | 3,004 |
| 1,000 | **led-protocols, float32** | 0.588 (0.584 to 0.593) | 3.47 (3.45 to 3.49) | 3.48 (3.46 to 3.51) |  | 1.18 / 1.18 | 288,059 | 3.51 | 1 | 3,004 |
| 1,000 | plain Python, float32 | 1.08 (1.07 to 1.08) | 4.09 (4.08 to 4.1) | 4.12 (4.08 to 4.13) |  |  | 244,670 | 4.23 | 1 | 3,004 |
| 1,000 | openpixelcontrol (C) | (1) | 8.63 (8.58 to 8.89) (2) | (2) |  |  | 115,931 | 8.61 | 2 | 3,004 |
| 1,000 | opc.py | 242 (241 to 246) | 250 (249 to 253) (2) | (2) |  |  | 3,993 | 252 | 1 | 3,004 |
| 10,000 | openpixelcontrol (C) | (1) | 12 (11.8 to 12.3) (2) | (2) |  |  | 83,618 | 12.1 | 2 | 30,004 |
| 10,000 | **led-protocols** | 1.12 (1.11 to 1.13) | 12.6 (12.5 to 12.8) | 12.6 (12.5 to 12.9) | (2) | 1.03 / 1.03 | 79,632 | 12.8 | 1 | 30,004 |
| 10,000 | plain Python | 1.17 (1.17 to 1.18) | 12.9 (12.7 to 12.9) | 12.9 (12.8 to 12.9) |  |  | 77,586 | 13.2 | 1 | 30,004 |
| 10,000 | plain Python, float32 | 3.57 (3.56 to 3.61) | 15.8 (15.7 to 15.9) | 15.8 (15.6 to 15.8) |  |  | 63,391 | 16.5 | 1 | 30,004 |
| 10,000 | **led-protocols, float32** | 4.46 (4.45 to 4.51) | 16.5 (16.3 to 16.6) | 16.6 (16.5 to 16.8) |  | 0.96 / 0.95 | 60,729 | 16.8 | 1 | 30,004 |
| 10,000 | opc.py | 2,635 (2,607 to 2,649) | 2,617 (2,606 to 2,634) (2) | (2) |  |  | 382 | 2,673 | 1 | 30,004 |

At 60 frames a second, in milliseconds:

| LEDs | Sender | Between frames: median | p99 | maximum | First to last packet: median | p99 | maximum | Frames arrived whole |
| ---: | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 1,000 | **led-protocols** | 16.667 | 16.677 | 16.684 | 0.000 | 0.000 | 0.000 | 100% |
| 1,000 | plain Python | 16.667 | 16.679 | 16.686 | 0.000 | 0.000 | 0.000 | 100% |
| 10,000 | **led-protocols** | 16.666 | 16.678 | 16.699 | 0.000 | 0.000 | 0.000 | 100% |
| 10,000 | plain Python | 16.667 | 16.681 | 16.693 | 0.000 | 0.000 | 0.000 | 100% |

What a light of 1,000 LEDs shows of it:

| Network | Sender | Frames shown whole | Time with two frames mixed | LEDs wrong at the end | Last picture right after |
| --- | --- | ---: | ---: | ---: | ---: |
| none | **led-protocols** | 100% | 0% | 0 | 0 ms |
| none | plain Python | 100% | 0% | 0 | 0 ms |
| 1 % loss | **led-protocols** | 98.11% | 0% | 0 | 0 ms |
| 1 % loss | plain Python | 98.11% | 0% | 0 | 0 ms |
| 0 to 10 ms delay | **led-protocols** | 100% | 0% | 0 | 9 ms |
| 0 to 10 ms delay | plain Python | 100% | 0% | 0 | 9 ms |

opc.py and openpixelcontrol (C): not in the last two tables (2).

### OSC, one message for each LED

One call at 60 frames a second:

| LEDs | Sender | Sending, µs | Slowest of a hundred, µs | Times as fast as the fastest library | Times as fast as plain Python |
| ---: | --- | ---: | ---: | ---: | ---: |
| 170 | **led-protocols** | 28.2 (27 to 29.1) | 50.1 | 22.93 | 16.34 |
| 170 | **led-protocols, float32** | 28.2 (27.2 to 28.7) | 49.3 |  | 16.16 |
| 170 | plain Python, float32 | 456 (451 to 463) | 496 |  |  |
| 170 | plain Python | 460 (453 to 469) | 525 |  |  |
| 170 | pyliblo3 | 646 (629 to 659) | 710 |  |  |
| 170 | python-osc | 1,429 (1,377 to 1,479) | 1,548 |  |  |
| 170 | oscpy | 1,495 (1,442 to 1,545) | 1,622 |  |  |
| 1,000 | **led-protocols** | 88.8 (86.2 to 93.4) | 126 | 34.88 | 24.99 |
| 1,000 | **led-protocols, float32** | 89.4 (86.8 to 96.2) | 131 |  | 24.74 |
| 1,000 | plain Python, float32 | 2,212 (2,166 to 2,275) | 2,339 |  |  |
| 1,000 | plain Python | 2,219 (2,172 to 2,274) | 2,361 |  |  |
| 1,000 | pyliblo3 | 3,097 (3,035 to 3,153) | 3,257 |  |  |
| 1,000 | python-osc | 7,193 (7,134 to 7,247) | 7,362 |  |  |
| 1,000 | oscpy | 7,749 (7,691 to 7,802) | 7,968 |  |  |

As fast as it goes:

| LEDs | Sender | Making, µs | Sending, µs | Sending without offload, µs | Times as fast as the fastest library, with / without offload | Times as fast as plain Python | Frames a second | CPU, µs | Packets | Bytes |
| ---: | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 170 | **led-protocols** | 1.56 (1.55 to 1.57) | 13.5 (13.4 to 13.6) | 61.4 (61.1 to 62.1) | 37.46 / 8.19 | 26.52 / 5.78 | 74,270 | 13.6 | 170 | 5,040 |
| 170 | **led-protocols, float32** | 1.62 (1.61 to 1.64) | 13.6 (13.5 to 13.7) | 61.5 (61.3 to 61.9) |  | 26.11 / 5.79 | 73,788 | 13.7 | 170 | 5,040 |
| 170 | plain Python, float32 | 18.9 (18.8 to 19) | 354 (353 to 356) | 356 (353 to 356) |  |  | 2,826 | 360 | 170 | 5,040 |
| 170 | plain Python | 19.8 (19.4 to 20) | 357 (355 to 358) | 355 (354 to 358) |  |  | 2,800 | 364 | 170 | 5,040 |
| 170 | pyliblo3 | (1) | 504 (503 to 506) | 503 (501 to 505) |  |  | 1,982 | 516 | 170 | 5,040 |
| 170 | python-osc | 791 (788 to 796) | 1,244 (1,241 to 1,250) | 1,238 (1,234 to 1,243) |  |  | 804 | 1,277 | 170 | 5,040 |
| 170 | oscpy | 786 (782 to 792) | 1,327 (1,316 to 1,337) | 1,330 (1,324 to 1,340) |  |  | 754 | 1,369 | 170 | 5,040 |
| 1,000 | **led-protocols** | 3.56 (3.55 to 3.6) | 62.1 (61.9 to 62.4) | 347 (345 to 348) | 47.32 / 8.51 | 33.44 / 6.00 | 16,096 | 63.3 | 1,000 | 31,600 |
| 1,000 | **led-protocols, float32** | 3.87 (3.84 to 3.91) | 62.6 (62.2 to 62.7) | 346 (344 to 347) |  | 33.15 / 6.00 | 15,980 | 63.6 | 1,000 | 31,600 |
| 1,000 | plain Python, float32 | 102 (101 to 104) | 2,075 (2,055 to 2,092) | 2,072 (2,058 to 2,088) |  |  | 482 | 2,134 | 1,000 | 31,600 |
| 1,000 | plain Python | 104 (103 to 104) | 2,077 (2,069 to 2,091) | 2,082 (2,071 to 2,095) |  |  | 481 | 2,140 | 1,000 | 31,600 |
| 1,000 | pyliblo3 | (1) | 2,940 (2,926 to 2,989) | 2,951 (2,933 to 2,972) |  |  | 340 | 3,031 | 1,000 | 31,600 |
| 1,000 | python-osc | 4,648 (4,633 to 4,664) | 7,293 (7,245 to 7,326) | 7,293 (7,255 to 7,344) |  |  | 137 | 7,428 | 1,000 | 31,600 |
| 1,000 | oscpy | 4,641 (4,586 to 4,661) | 7,767 (7,725 to 7,800) | 7,806 (7,767 to 7,902) |  |  | 129 | 8,081 | 1,000 | 31,600 |

At 60 frames a second, in milliseconds:

| LEDs | Sender | Between frames: median | p99 | maximum | First to last packet: median | p99 | maximum | Frames arrived whole |
| ---: | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 170 | **led-protocols** | 16.667 | 16.681 | 16.693 | 0.312 | 0.404 | 0.418 | 100% |
| 170 | python-osc | 16.666 | 16.698 | 16.737 | 1.322 | 1.396 | 1.451 | 100% |
| 170 | pyliblo3 | 16.667 | 16.701 | 16.728 | 0.627 | 0.693 | 0.720 | 100% |
| 170 | oscpy | 16.666 | 16.703 | 16.817 | 1.459 | 1.537 | 1.625 | 100% |
| 170 | plain Python | 16.666 | 16.696 | 17.140 | 0.498 | 0.580 | 0.824 | 100% |

What a light of 170 LEDs shows of it:

| Network | Sender | Frames shown whole | Time with two frames mixed | LEDs wrong at the end | Last picture right after |
| --- | --- | ---: | ---: | ---: | ---: |
| none | **led-protocols** | 100% | 0.24% | 0 | 0 ms |
| none | python-osc | 100% | 5.92% | 0 | 1 ms |
| none | pyliblo3 | 100% | 2.56% | 0 | 1 ms |
| none | oscpy | 100% | 6.15% | 0 | 1 ms |
| none | plain Python | 100% | 1.54% | 0 | 0 ms |
| 1 % loss | **led-protocols** | 19.11% | 75.12% | 0 | 1,017 ms |
| 1 % loss | python-osc | 19.11% | 60.82% | 0 | 17 ms |
| 1 % loss | pyliblo3 | 19.11% | 60.25% | 0 | 17 ms |
| 1 % loss | oscpy | 19.11% | 60.82% | 0 | 17 ms |
| 1 % loss | plain Python | 19.11% | 59.99% | 0 | 17 ms |
| 0 to 10 ms delay | **led-protocols** | 100% | 45.54% | 0 | 10 ms |
| 0 to 10 ms delay | python-osc | 100% | 48.54% | 0 | 11 ms |
| 0 to 10 ms delay | pyliblo3 | 100% | 46.30% | 0 | 10 ms |
| 0 to 10 ms delay | oscpy | 100% | 48.88% | 0 | 11 ms |
| 0 to 10 ms delay | plain Python | 100% | 45.88% | 0 | 10 ms |

### OSC, one message for all LEDs

One call at 60 frames a second:

| LEDs | Sender | Sending, µs | Slowest of a hundred, µs | Times as fast as the fastest library | Times as fast as plain Python |
| ---: | --- | ---: | ---: | ---: | ---: |
| 170 | **led-protocols** | 11.9 (11.4 to 12.6) | 29 | 74.90 | 2.26 |
| 170 | **led-protocols, float32** | 12.2 (11.5 to 13.1) | 31.2 |  | 1.88 |
| 170 | plain Python, float32 | 22.9 (21.8 to 23.6) | 71.3 |  |  |
| 170 | plain Python | 27 (25.7 to 30.5) | 81.3 |  |  |
| 170 | python-osc | 893 (860 to 915) | 979 |  |  |
| 1,000 | **led-protocols** | 18.7 (17.9 to 20.6) | 36.9 | 264.61 | 1.83 |
| 1,000 | **led-protocols, float32** | 19.4 (18.9 to 20.9) | 45.7 |  | 1.55 |
| 1,000 | plain Python, float32 | 30.1 (28.8 to 31.5) | 66.2 |  |  |
| 1,000 | plain Python | 34.2 (32.7 to 36.7) | 78.1 |  |  |
| 1,000 | python-osc | 4,956 (4,897 to 5,018) | 9,129 |  |  |

As fast as it goes:

| LEDs | Sender | Making, µs | Sending, µs | Sending without offload, µs | Times as fast as the fastest library, with / without offload | Times as fast as plain Python | Frames a second | CPU, µs | Packets | Bytes |
| ---: | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 170 | **led-protocols** | 0.379 (0.37 to 0.383) | 2.92 (2.9 to 2.93) | 2.92 (2.9 to 2.93) | 250.51 / 253.63 | 1.88 / 1.86 | 342,627 | 2.94 | 1 | 2,900 |
| 170 | **led-protocols, float32** | 0.436 (0.43 to 0.44) | 2.99 (2.98 to 3) | 2.99 (2.98 to 3.01) |  | 1.56 / 1.57 | 334,609 | 3.03 | 1 | 2,900 |
| 170 | plain Python, float32 | 1.93 (1.91 to 1.93) | 4.66 (4.63 to 4.7) | 4.7 (4.64 to 4.74) |  |  | 214,619 | 4.76 | 1 | 2,900 |
| 170 | plain Python | 2.65 (2.64 to 2.66) | 5.48 (5.47 to 5.5) | 5.44 (5.42 to 5.48) |  |  | 182,396 | 5.66 | 1 | 2,900 |
| 170 | python-osc | 732 (726 to 736) | 731 (728 to 739) | 740 (738 to 741) |  |  | 1,368 | 747 | 1 | 2,900 |
| 1,000 | **led-protocols** | 1.06 (1.05 to 1.07) | 8.08 (8.06 to 8.11) | 8.11 (8.07 to 8.12) | 619.51 / 614.32 | 1.37 / 1.36 | 123,754 | 8.18 | 1 | 17,012 |
| 1,000 | **led-protocols, float32** | 1.37 (1.37 to 1.38) | 8.37 (8.35 to 8.4) | 8.36 (8.34 to 8.39) |  | 1.19 / 1.20 | 119,409 | 8.56 | 1 | 17,012 |
| 1,000 | plain Python, float32 | 2.68 (2.66 to 2.71) | 9.98 (9.93 to 10) | 10 (9.97 to 10.1) |  |  | 100,155 | 10.2 | 1 | 17,012 |
| 1,000 | plain Python | 3.57 (3.55 to 3.59) | 11 (11 to 11.1) | 11 (11 to 11.1) |  |  | 90,555 | 11.4 | 1 | 17,012 |
| 1,000 | python-osc | 4,958 (4,925 to 5,007) | 5,006 (4,987 to 5,029) | 4,979 (4,965 to 4,994) |  |  | 200 | 5,138 | 1 | 17,012 |

At 60 frames a second, in milliseconds:

| LEDs | Sender | Between frames: median | p99 | maximum | First to last packet: median | p99 | maximum | Frames arrived whole |
| ---: | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 170 | **led-protocols** | 16.667 | 16.679 | 16.692 | 0.000 | 0.000 | 0.000 | 100% |
| 170 | python-osc | 16.686 | 16.765 | 16.853 | 0.000 | 0.000 | 0.000 | 100% |
| 170 | plain Python | 16.667 | 16.690 | 16.994 | 0.000 | 0.000 | 0.000 | 100% |

What a light of 170 LEDs shows of it:

| Network | Sender | Frames shown whole | Time with two frames mixed | LEDs wrong at the end | Last picture right after |
| --- | --- | ---: | ---: | ---: | ---: |
| none | **led-protocols** | 100% | 0% | 0 | 0 ms |
| none | python-osc | 100% | 0% | 0 | 1 ms |
| none | plain Python | 100% | 0% | 0 | 0 ms |
| 1 % loss | **led-protocols** | 98.11% | 0% | 0 | 0 ms |
| 1 % loss | python-osc | 98.11% | 0% | 0 | 1 ms |
| 1 % loss | plain Python | 98.11% | 0% | 0 | 0 ms |
| 0 to 10 ms delay | **led-protocols** | 100% | 0% | 0 | 9 ms |
| 0 to 10 ms delay | python-osc | 100% | 0% | 0 | 10 ms |
| 0 to 10 ms delay | plain Python | 100% | 0% | 0 | 9 ms |

### Left out

- sacn/50000/led-protocols: its rounds differ by 15% (offload)
- artnet/10000/QLC+: its rounds differ by 7% (offload)
- artnet/50000/led-protocols: its rounds differ by 12% (offload)
- ddp/50000/led-protocols: its rounds differ by 14% (offload)
- opc/170/openpixelcontrol (C): its rounds differ by 6% (stream)

- (1) It can't make packets without sending them.
- (2) It uses TCP, over loopback, where the time has the receiving side in it. So it can't be compared with the others.
- (3) The rounds differ by too much to give a number.
- (4) Nothing to compare with: a sender that could be the fastest is left out or wasn't measured.
- (5) The rounds differ by more than 10 %, too much to give a number.

### Version 0.13.0 beside 0.12.0

On the same computer on 2 January 2027: the single calls at 22:56, and the rest right after the tables above. The
single calls were measured twice, as something had disturbed the first time. All of them are from the second time.

Microseconds for one call at 60 frames a second:

| Protocol | LEDs | 0.12.0 | 0.13.0 | Times as fast |
| --- | ---: | ---: | ---: | ---: |
| sACN (E1.31), with sync packets | 170 | 21.1 | 14 | 1.51 |
| sACN (E1.31), with sync packets | 1,000 | (1) | 16.2 | (1) |
| sACN (E1.31), with sync packets | 10,000 | 106 | 24.8 | 4.28 |
| Art-Net | 170 | 21.3 | 10.9 | 1.95 |
| Art-Net | 1,000 | (1) | 12.9 | (1) |
| Art-Net | 10,000 | 106 | 17.8 | 5.97 |
| DDP | 170 | 17 | 10.7 | 1.59 |
| DDP | 1,000 | 20.9 | 12.1 | 1.72 |
| DDP | 10,000 | 48.8 | 15.9 | 3.07 |
| WLED's UDP realtime (DNRGB) | 170 | (1) | (1) | (1) |
| WLED's UDP realtime (DNRGB) | 1,000 | (1) | 12.5 | (1) |
| WLED's UDP realtime (DNRGB) | 10,000 | 62.8 | 17.2 | 3.65 |
| Open Pixel Control | 170 | (1) | 10.5 | (1) |
| Open Pixel Control | 1,000 | 19.7 | 12.4 | 1.59 |
| Open Pixel Control | 10,000 | 32.3 | 25.6 | 1.26 |
| OSC, one message for each LED | 170 | 256 | 28.7 | 8.91 |
| OSC, one message for each LED | 1,000 | 1,285 | 89 | 14.44 |
| OSC, one message for all LEDs | 170 | (1) | 12.1 | (1) |
| OSC, one message for all LEDs | 1,000 | (1) | (1) | (1) |

Microseconds for a frame, one after the other, on a card that cuts:

| Protocol | LEDs | 0.12.0 | 0.13.0 | Times as fast |
| --- | ---: | ---: | ---: | ---: |
| sACN (E1.31), with sync packets | 170 | 6.15 | 4.13 | 1.49 |
| sACN (E1.31), with sync packets | 1,000 | 11.9 | 4.75 | 2.51 |
| sACN (E1.31), with sync packets | 10,000 | 72.8 | 9.55 | 7.63 |
| Art-Net | 170 | 4.67 | 2.29 | 2.04 |
| Art-Net | 1,000 | 10.6 | 2.88 | 3.67 |
| Art-Net | 10,000 | 71.8 | 6.05 | 11.87 |
| Art-Net | 50,000 | 346 | 34.1 | 10.15 |
| DDP | 170 | 3.96 | 2.29 | 1.73 |
| DDP | 1,000 | 6.44 | 2.72 | 2.37 |
| DDP | 10,000 | 28.1 | 4.87 | 5.77 |
| WLED's UDP realtime (DNRGB) | 170 | 4.55 | 2.32 | 1.96 |
| WLED's UDP realtime (DNRGB) | 1,000 | 7.76 | 2.77 | 2.80 |
| WLED's UDP realtime (DNRGB) | 10,000 | 38.1 | 5.38 | 7.07 |
| Open Pixel Control | 170 | 4.05 | 2.25 | 1.80 |
| Open Pixel Control | 1,000 | 5.03 | 3.23 | 1.56 |
| Open Pixel Control | 10,000 | 14.7 | 12.7 | 1.16 |
| OSC, one message for each LED | 170 | 191 | 13.5 | 14.11 |
| OSC, one message for each LED | 1,000 | 1,108 | 61.9 | 17.90 |
| OSC, one message for all LEDs | 170 | 5.7 | 2.94 | 1.94 |
| OSC, one message for all LEDs | 1,000 | 14.2 | 8.07 | 1.76 |

The same on a card that leaves the cutting to Linux:

| Protocol | LEDs | 0.12.0 | 0.13.0 | Times as fast |
| --- | ---: | ---: | ---: | ---: |
| sACN (E1.31), with sync packets | 170 | 6.14 | 4.13 | 1.49 |
| sACN (E1.31), with sync packets | 1,000 | 11.9 | 6.41 | 1.86 |
| sACN (E1.31), with sync packets | 10,000 | 73.2 | 26 | 2.81 |
| Art-Net | 170 | 4.73 | 2.3 | 2.06 |
| Art-Net | 1,000 | 10.6 | 4.49 | 2.35 |
| Art-Net | 10,000 | 72.4 | 22.6 | 3.20 |
| Art-Net | 50,000 | 345 | 120 | 2.87 |
| DDP | 170 | 4 | 2.3 | 1.74 |
| DDP | 1,000 | 6.44 | 3.63 | 1.77 |
| DDP | 10,000 | 28.3 | 10.2 | 2.76 |
| WLED's UDP realtime (DNRGB) | 170 | 4.57 | 2.34 | 1.96 |
| WLED's UDP realtime (DNRGB) | 1,000 | 7.77 | 3.68 | 2.11 |
| WLED's UDP realtime (DNRGB) | 10,000 | 38 | 10.8 | 3.50 |
| Open Pixel Control | 170 | 4.03 | 2.24 | 1.80 |
| Open Pixel Control | 1,000 | 5.03 | 3.17 | 1.59 |
| Open Pixel Control | 10,000 | 14.8 | 12.7 | 1.16 |
| OSC, one message for each LED | 170 | 190 | 61.3 | 3.09 |
| OSC, one message for each LED | 1,000 | 1,107 | 348 | 3.18 |
| OSC, one message for all LEDs | 170 | 5.75 | 2.95 | 1.95 |
| OSC, one message for all LEDs | 1,000 | 14.3 | 8.06 | 1.77 |

(1) The rounds differ by more than 10 %, too much to give a number.

Left out of this comparison:

- sacn/50000/led-protocols with sync: 0.13.0: its rounds differ by 16% (offload)
- ddp/50000/led-protocols: 0.13.0: its rounds differ by 10% (plain)
- realtime/50000/led-protocols: 0.13.0: its rounds differ by 12% (offload)
