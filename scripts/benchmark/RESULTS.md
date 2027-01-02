# All results

The tables behind [BENCHMARKS.md](../../BENCHMARKS.md), which says how they were made and what they don't
tell.

> **Draft.** These are of 1 January 2027 and have only the other senders. One run with 0.13.0
> replaces them.

- Computer: AMD Ryzen 7 5800X 8-Core Processor, 12 threads
- System: Linux-6.12.124+deb13-cloud-amd64-x86_64-with-glibc2.41
- Python 3.13.18, NumPy 2.5.5
- Compiler of the senders in C and C++: g++ (Debian 14.2.0-19) 14.2.0
- Largest receive buffer: 16,777,216 bytes (net.core.rmem_max)
- Usual send buffer: 212,992 bytes (net.core.wmem_default)
- Load average while measuring: 1.0 to 5.3

| Sender | Version | Measured | Written in | License |
| --- | --- | --- | --- | --- |
| [plain Python](src/benchmark/plain.py) |  | 2027-01-01 19:41 to 19:49 | Python | MIT OR Apache-2.0 |
| [sacn](https://github.com/Hundemeier/sacn) | 1.11.0 | 2027-01-01 19:39 to 19:48 | Python | MIT |
| [stupidArtnet](https://github.com/cpvalente/stupidArtnet) | 1.6.0 | 2027-01-01 19:40 to 19:48 | Python | MIT |
| [PyArtNet](https://github.com/spacemanspiff2007/PyArtNet) | 2.0 | 2027-01-01 19:39 to 19:49 | Python | GPL-3.0-or-later |
| [aioddp](https://github.com/amattas/aioddp) | 0.1.0 | 2027-01-01 19:41 to 19:49 | Python | Apache-2.0 |
| [python-osc](https://github.com/attwad/python-osc) | 1.10.3 | 2027-01-01 19:42 to 19:50 | Python | Unlicense |
| [oscpy](https://github.com/kivy/oscpy) | 0.6.0 | 2027-01-01 19:42 to 19:50 | Python | MIT |
| [pyliblo3](https://github.com/gesellkammer/pyliblo3) | 0.17.0 | 2027-01-01 19:42 to 19:50 | C, from Python | LGPL-2.1-or-later |
| [opc.py](https://github.com/zestyping/openpixelcontrol) | f97b10278a13 | 2027-01-01 19:42 to 19:50 | Python | Apache-2.0 |
| [openpixelcontrol (C)](https://github.com/zestyping/openpixelcontrol) | f97b10278a13 | 2027-01-01 19:42 to 19:50 | C | Apache-2.0 |
| [QLC+](https://github.com/mcallegari/qlcplus) | 20e54a5145d4 | 2027-01-01 19:39 to 19:49 | C++ with Qt | Apache-2.0 |
| [OLA](https://github.com/OpenLightingProject/ola) | 3f870a79b69e | 2027-01-01 19:39 to 19:48 | C++ | LGPL-2.1 and GPL-2.0 |

### In short

QLC+, OLA and openpixelcontrol (C) are timed in their own C++, and all others from Python, so that the cost of the call from Python is in their time. That is how each of them is used.

Microseconds for one frame at 60 frames a second, when the program sleeps in between:

| Protocol | Sender | 170 LEDs | 1,000 LEDs | 10,000 LEDs |
| --- | --- | ---: | ---: | ---: |
| sACN (E1.31) | sacn | 99.2 | 383 | 2,809 |
|  | PyArtNet | 210 | 1,104 | 9,367 |
|  | QLC+ | 11.9 | (5) | 200 |
|  | OLA | 10.4 | 26.8 | 189 |
| Art-Net | stupidArtnet | 15.7 | 36.6 | 233 |
|  | PyArtNet | 212 | 1,075 | 9,224 |
|  | QLC+ | 12.3 | 31.2 | 210 |
| DDP | aioddp | 38 | 52.6 | 140 |
|  | plain Python | 10.9 | 19 | 72 |
| WLED's UDP realtime (DNRGB) | plain Python | 10.6 | 18.3 | 68.2 |
| Open Pixel Control | opc.py (2) | 77.3 | 319 | 2,821 |
|  | openpixelcontrol (C) (2) | 23.2 | 24.4 | 27.7 |
| OSC, one message for each LED | python-osc | 1,410 | 7,291 |  |
|  | pyliblo3 | 629 | 3,062 |  |
|  | oscpy | 1,483 | 7,739 |  |
| OSC, one message for all LEDs | python-osc | 878 | 4,925 |  |

Microseconds for a frame, one right after the other:

| Protocol | Sender | 170 LEDs | 1,000 LEDs | 10,000 LEDs | 50,000 LEDs |
| --- | --- | ---: | ---: | ---: | ---: |
| sACN (E1.31) | sacn | 53.9 | 282 | 2,722 | 13,602 |
|  | PyArtNet | 159 | 923 | 9,241 | 46,485 |
|  | QLC+ | 2.62 | 15.9 | 155 | 779 |
|  | OLA | 2.49 | 15.2 | 150 | 754 |
| Art-Net | stupidArtnet | 3.18 | 18.2 | 177 | 884 |
|  | PyArtNet | 159 | 929 | 9,219 | 46,018 |
|  | QLC+ | 2.73 | 16.5 | 162 | 811 |
| DDP | aioddp | 8.37 | 16.7 | 90.7 | 434 |
|  | plain Python | 3.07 | 9.26 | 64.6 | 323 |
| WLED's UDP realtime (DNRGB) | plain Python | 3 | 8.98 | 62.1 | 310 |
| Open Pixel Control | opc.py (2) | 47.2 | 250 | 2,648 |  |
|  | openpixelcontrol (C) (2) | 9.42 | 8.6 | 12.5 |  |
| OSC, one message for each LED | python-osc | 1,239 | 7,250 |  |  |
|  | pyliblo3 | 503 | 2,920 |  |  |
|  | oscpy | 1,335 | 7,835 |  |  |
| OSC, one message for all LEDs | python-osc | 732 | 4,977 |  |  |

### sACN (E1.31)

One call at 60 frames a second:

| LEDs | Sender | Sending, µs | Slowest of a hundred, µs | Times as fast as the fastest library | Times as fast as plain Python |
| ---: | --- | ---: | ---: | ---: | ---: |
| 170 | OLA | 10.4 (10.1 to 11.2) | 26.3 |  |  |
| 170 | QLC+ | 11.9 (11.1 to 14) | 30.1 |  |  |
| 170 | sacn | 99.2 (95.9 to 108) | 181 |  |  |
| 170 | PyArtNet | 210 (205 to 215) | 249 |  |  |
| 1,000 | OLA | 26.8 (26.4 to 28) | 43.6 |  |  |
| 1,000 | QLC+ | (5) | (5) |  |  |
| 1,000 | sacn | 383 (376 to 392) | 429 |  |  |
| 1,000 | PyArtNet | 1,104 (1,060 to 1,144) | 1,233 |  |  |
| 10,000 | OLA | 189 (188 to 194) | 208 |  |  |
| 10,000 | QLC+ | 200 (198 to 205) | 231 |  |  |
| 10,000 | sacn | 2,809 (2,764 to 2,862) | 2,961 |  |  |
| 10,000 | PyArtNet | 9,367 (9,291 to 9,439) | 9,606 |  |  |

As fast as it goes:

| LEDs | Sender | Making, µs | Sending, µs | Sending without offload, µs | Times as fast as the fastest library, with / without offload | Times as fast as plain Python | Frames a second | CPU, µs | Packets | Bytes |
| ---: | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 170 | OLA | 0.163 (0.163 to 0.165) | 2.49 (2.48 to 2.51) | 2.5 (2.49 to 2.52) |  |  | 401,036 | 2.55 | 1 | 636 |
| 170 | QLC+ | 0.0961 (0.0953 to 0.0974) | 2.62 (2.61 to 2.64) | 2.63 (2.62 to 2.64) |  |  | 381,341 | 2.66 | 1 | 638 |
| 170 | sacn | 47.4 (47.2 to 47.6) | 53.9 (53.7 to 54.1) | 53.9 (53.8 to 54.1) |  |  | 18,570 | 54.8 | 2 | 687 |
| 170 | PyArtNet | 156 (156 to 160) | 159 (158 to 161) | 158 (157 to 160) |  |  | 6,283 | 165 | 1 | 636 |
| 1,000 | OLA | 0.987 (0.98 to 0.994) | 15.2 (15.1 to 15.3) | 15.2 (15.1 to 15.3) |  |  | 65,777 | 15.6 | 6 | 3,756 |
| 1,000 | QLC+ | 0.584 (0.579 to 0.59) | 15.9 (15.8 to 16) | 15.8 (15.8 to 16.1) |  |  | 63,084 | 16.5 | 6 | 3,828 |
| 1,000 | sacn | 262 (262 to 263) | 282 (282 to 283) | 283 (282 to 284) |  |  | 3,541 | 292 | 7 | 3,877 |
| 1,000 | PyArtNet | 903 (899 to 909) | 923 (920 to 935) | 932 (924 to 937) |  |  | 1,084 | 934 | 6 | 3,756 |
| 10,000 | OLA | 10.9 (10.6 to 11) | 150 (149 to 151) | 150 (150 to 151) |  |  | 6,673 | 154 | 59 | 37,434 |
| 10,000 | QLC+ | 5.94 (5.88 to 5.98) | 155 (155 to 156) | 156 (155 to 157) |  |  | 6,442 | 159 | 59 | 37,642 |
| 10,000 | sacn | 2,558 (2,552 to 2,576) | 2,722 (2,717 to 2,728) | 2,729 (2,720 to 2,751) |  |  | 367 | 2,814 | 60 | 37,691 |
| 10,000 | PyArtNet | 9,043 (9,022 to 9,060) | 9,241 (9,158 to 9,370) | 9,300 (9,263 to 9,325) |  |  | 108 | 9,619 | 59 | 37,434 |
| 50,000 | OLA | (3) | 754 (752 to 762) | 752 (748 to 754) |  |  | 1,326 | 774 | 295 | 187,170 |
| 50,000 | QLC+ | 29.1 (28.8 to 29.4) | 779 (776 to 785) | 777 (775 to 783) |  |  | 1,283 | 798 | 295 | 188,210 |
| 50,000 | sacn | 12,807 (12,763 to 12,852) | 13,602 (13,542 to 13,635) | 13,604 (13,563 to 13,688) |  |  | 74 | 14,679 | 296 | 188,259 |
| 50,000 | PyArtNet | 45,443 (45,185 to 45,592) | 46,485 (46,265 to 46,790) | 46,418 (46,058 to 46,837) |  |  | 22 | 46,632 | 295 | 187,170 |

At 60 frames a second, in milliseconds:

| LEDs | Sender | Between frames: median | p99 | maximum | First to last packet: median | p99 | maximum | Frames arrived whole |
| ---: | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 1,000 | sacn | 16.662 | 16.746 | 16.776 | 0.046 | 0.058 | 0.079 | 100% |
| 1,000 | PyArtNet | 16.679 | 16.758 | 16.822 | 0.026 | 0.042 | 0.064 | 100% |
| 1,000 | QLC+ | 16.666 | 16.690 | 16.722 | 0.022 | 0.029 | 0.050 | 100% |
| 1,000 | OLA | 16.666 | 16.689 | 17.041 | 0.021 | 0.025 | 0.032 | 100% |
| 10,000 | sacn | 16.664 | 16.764 | 16.887 | 0.439 | 0.482 | 0.536 | 100% |
| 10,000 | PyArtNet | 16.669 | 16.814 | 18.799 | 0.279 | 0.302 | 0.321 | 100% |
| 10,000 | QLC+ | 16.667 | 16.697 | 17.850 | 0.202 | 0.249 | 0.257 | 100% |
| 10,000 | OLA | 16.666 | 16.695 | 16.715 | 0.197 | 0.244 | 0.264 | 100% |

What a light of 1,000 LEDs shows of it:

| Network | Sender | Frames shown whole | Time with two frames mixed | LEDs wrong at the end | Last picture right after |
| --- | --- | ---: | ---: | ---: | ---: |
| none | sacn | 100% | 2.30% | 0 | 13 ms |
| none | PyArtNet | 100% | 0.80% | 0 | 1 ms |
| none | QLC+ | 100% | 0% | 0 | 0 ms |
| none | OLA | 100% | 0% | 0 | 0 ms |
| 1 % loss | sacn | 92.44% | 7.77% | 0 | 27 ms |
| 1 % loss | PyArtNet | 92.44% | 6.73% | 0 | 17 ms |
| 1 % loss | QLC+ | 92.44% | 6.03% | 0 | 17 ms |
| 1 % loss | OLA | 92.44% | 6.03% | 0 | 17 ms |
| 0 to 10 ms delay | sacn | 61.56% | 33.63% | 0 | 12 ms |
| 0 to 10 ms delay | PyArtNet | 61.22% | 33.90% | 0 | 12 ms |
| 0 to 10 ms delay | QLC+ | 61.33% | 33.63% | 0 | 12 ms |
| 0 to 10 ms delay | OLA | 61.56% | 33.63% | 0 | 11 ms |

### Art-Net

One call at 60 frames a second:

| LEDs | Sender | Sending, µs | Slowest of a hundred, µs | Times as fast as the fastest library | Times as fast as plain Python |
| ---: | --- | ---: | ---: | ---: | ---: |
| 170 | QLC+ | 12.3 (11.6 to 13.9) | 33.4 |  |  |
| 170 | stupidArtnet | 15.7 (15 to 17.9) | 40.8 |  |  |
| 170 | PyArtNet | 212 (207 to 217) | 248 |  |  |
| 1,000 | QLC+ | 31.2 (30 to 35.3) | 58 |  |  |
| 1,000 | stupidArtnet | 36.6 (35.9 to 38.2) | 61.1 |  |  |
| 1,000 | PyArtNet | 1,075 (1,035 to 1,110) | 1,162 |  |  |
| 10,000 | QLC+ | 210 (208 to 216) | 244 |  |  |
| 10,000 | stupidArtnet | 233 (226 to 240) | 286 |  |  |
| 10,000 | PyArtNet | 9,224 (9,144 to 9,318) | 9,527 |  |  |

As fast as it goes:

| LEDs | Sender | Making, µs | Sending, µs | Sending without offload, µs | Times as fast as the fastest library, with / without offload | Times as fast as plain Python | Frames a second | CPU, µs | Packets | Bytes |
| ---: | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 170 | QLC+ | 0.16 (0.159 to 0.164) | 2.73 (2.72 to 2.77) | 2.73 (2.72 to 2.74) |  |  | 365,909 | 2.79 | 1 | 530 |
| 170 | stupidArtnet | 0.577 (0.569 to 0.59) | 3.18 (3.16 to 3.19) | 3.17 (3.15 to 3.19) |  |  | 314,349 | 3.25 | 1 | 528 |
| 170 | PyArtNet | 155 (154 to 157) | 159 (158 to 160) | 158 (157 to 160) |  |  | 6,307 | 164 | 1 | 528 |
| 1,000 | QLC+ | 0.997 (0.99 to 1.01) | 16.5 (16.4 to 16.6) | 16.4 (16.4 to 16.5) |  |  | 60,679 | 16.7 | 6 | 3,180 |
| 1,000 | stupidArtnet | 2.8 (2.78 to 2.83) | 18.2 (18.2 to 18.3) | 18.3 (18.2 to 18.4) |  |  | 54,854 | 19.1 | 6 | 3,108 |
| 1,000 | PyArtNet | 904 (898 to 908) | 929 (912 to 934) | 924 (918 to 949) |  |  | 1,077 | 941 | 6 | 3,108 |
| 10,000 | QLC+ | 9.85 (9.77 to 9.96) | 162 (161 to 163) | 162 (161 to 163) |  |  | 6,170 | 168 | 59 | 31,270 |
| 10,000 | stupidArtnet | 25.6 (25.1 to 26.4) | 177 (176 to 179) | 178 (177 to 178) |  |  | 5,636 | 179 | 59 | 31,062 |
| 10,000 | PyArtNet | 9,040 (9,005 to 9,068) | 9,219 (9,177 to 9,238) | 9,211 (9,165 to 9,259) |  |  | 108 | 9,515 | 59 | 31,062 |
| 50,000 | QLC+ | 51.5 (51.2 to 51.8) | 811 (809 to 821) | 817 (810 to 828) |  |  | 1,233 | 828 | 295 | 156,350 |
| 50,000 | stupidArtnet | 130 (129 to 131) | 884 (877 to 890) | 882 (880 to 887) |  |  | 1,131 | 884 | 295 | 155,310 |
| 50,000 | PyArtNet | 45,290 (45,119 to 45,473) | 46,018 (45,782 to 46,224) | 45,854 (45,724 to 46,211) |  |  | 22 | 46,332 | 295 | 155,310 |

At 60 frames a second, in milliseconds:

| LEDs | Sender | Between frames: median | p99 | maximum | First to last packet: median | p99 | maximum | Frames arrived whole |
| ---: | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 1,000 | stupidArtnet | 16.666 | 16.685 | 18.384 | 0.025 | 0.036 | 0.062 | 100% |
| 1,000 | PyArtNet | 16.679 | 16.752 | 16.880 | 0.023 | 0.034 | 0.049 | 100% |
| 1,000 | QLC+ | 16.666 | 16.691 | 16.730 | 0.022 | 0.030 | 0.044 | 100% |
| 10,000 | stupidArtnet | 16.666 | 16.688 | 16.740 | 0.232 | 0.307 | 0.368 | 100% |
| 10,000 | PyArtNet | 16.665 | 16.804 | 16.895 | 0.255 | 0.268 | 0.298 | 100% |
| 10,000 | QLC+ | 16.666 | 16.691 | 19.737 | 0.218 | 0.268 | 0.291 | 100% |

What a light of 1,000 LEDs shows of it:

| Network | Sender | Frames shown whole | Time with two frames mixed | LEDs wrong at the end | Last picture right after |
| --- | --- | ---: | ---: | ---: | ---: |
| none | stupidArtnet | 100% | 0% | 0 | 0 ms |
| none | PyArtNet | 100% | 0.71% | 0 | 1 ms |
| none | QLC+ | 100% | 0% | 0 | 0 ms |
| 1 % loss | stupidArtnet | 92.44% | 6.03% | 0 | 17 ms |
| 1 % loss | PyArtNet | 92.44% | 6.72% | 0 | 19 ms |
| 1 % loss | QLC+ | 92.44% | 6.03% | 0 | 17 ms |
| 0 to 10 ms delay | stupidArtnet | 61.56% | 33.63% | 0 | 11 ms |
| 0 to 10 ms delay | PyArtNet | 61.11% | 33.98% | 0 | 12 ms |
| 0 to 10 ms delay | QLC+ | 61.44% | 33.55% | 0 | 12 ms |

### DDP

One call at 60 frames a second:

| LEDs | Sender | Sending, µs | Slowest of a hundred, µs | Times as fast as the fastest library | Times as fast as plain Python |
| ---: | --- | ---: | ---: | ---: | ---: |
| 170 | plain Python | 10.9 (10.5 to 12.4) | 29.2 |  |  |
| 170 | aioddp | 38 (36.6 to 43.7) | 81.8 |  |  |
| 1,000 | plain Python | 19 (18.3 to 21.2) | 38.8 |  |  |
| 1,000 | aioddp | 52.6 (50.5 to 62.1) | 109 |  |  |
| 10,000 | plain Python | 72 (69.1 to 79.4) | 117 |  |  |
| 10,000 | aioddp | 140 (137 to 150) | 193 |  |  |

As fast as it goes:

| LEDs | Sender | Making, µs | Sending, µs | Sending without offload, µs | Times as fast as the fastest library, with / without offload | Times as fast as plain Python | Frames a second | CPU, µs | Packets | Bytes |
| ---: | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 170 | plain Python | 0.501 (0.494 to 0.507) | 3.07 (3.06 to 3.09) | 3.09 (3.07 to 3.1) |  |  | 325,345 | 3.15 | 1 | 520 |
| 170 | aioddp | 5.46 (5.42 to 5.53) | 8.37 (8.31 to 8.43) | 8.41 (8.37 to 8.45) |  |  | 119,484 | 8.54 | 1 | 520 |
| 1,000 | plain Python | 1.41 (1.4 to 1.44) | 9.26 (9.23 to 9.3) | 9.24 (9.22 to 9.27) |  |  | 107,991 | 9.67 | 3 | 3,030 |
| 1,000 | aioddp | 8.82 (8.73 to 8.85) | 16.7 (16.6 to 16.8) | 16.8 (16.7 to 16.8) |  |  | 59,766 | 17.2 | 3 | 3,030 |
| 10,000 | plain Python | 9.44 (9.4 to 9.65) | 64.6 (64.4 to 65) | 64.7 (64.6 to 65) |  |  | 15,477 | 67.1 | 21 | 30,210 |
| 10,000 | aioddp | 37.8 (37.7 to 38) | 90.7 (90.3 to 91.2) | 90.9 (90.5 to 91.1) |  |  | 11,029 | 92.2 | 21 | 30,210 |
| 50,000 | plain Python | 46.6 (46.5 to 46.8) | 323 (322 to 325) | 324 (323 to 325) |  |  | 3,093 | 336 | 105 | 151,050 |
| 50,000 | aioddp | 172 (171 to 173) | 434 (432 to 436) | 431 (427 to 435) |  |  | 2,304 | 440 | 105 | 151,050 |

At 60 frames a second, in milliseconds:

| LEDs | Sender | Between frames: median | p99 | maximum | First to last packet: median | p99 | maximum | Frames arrived whole |
| ---: | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 1,000 | aioddp | 16.666 | 16.717 | 17.146 | 0.010 | 0.015 | 0.032 | 100% |
| 1,000 | plain Python | 16.667 | 16.684 | 16.778 | 0.012 | 0.020 | 0.233 | 100% |
| 10,000 | aioddp | 16.666 | 16.707 | 16.932 | 0.070 | 0.112 | 0.129 | 100% |
| 10,000 | plain Python | 16.666 | 16.690 | 17.130 | 0.094 | 0.108 | 0.141 | 100% |
| 50,000 | aioddp | 16.671 | 16.734 | 16.897 | 0.351 | 0.408 | 0.459 | 100% |
| 50,000 | plain Python | 16.666 | 16.687 | 16.718 | 0.419 | 0.499 | 1.164 | 100% |

What a light of 1,000 LEDs shows of it:

| Network | Sender | Frames shown whole | Time with two frames mixed | LEDs wrong at the end | Last picture right after |
| --- | --- | ---: | ---: | ---: | ---: |
| none | aioddp | 100% | 0% | 0 | 0 ms |
| none | plain Python | 100% | 0% | 0 | 0 ms |
| 1 % loss | aioddp | 95.67% | 1.55% | 0 | 0 ms |
| 1 % loss | plain Python | 95.67% | 1.55% | 0 | 0 ms |
| 0 to 10 ms delay | aioddp | 64.22% | 29.60% | 0 | 23 ms |
| 0 to 10 ms delay | plain Python | 63.89% | 29.89% | 0 | 23 ms |

### WLED's UDP realtime (DNRGB)

One call at 60 frames a second:

| LEDs | Sender | Sending, µs | Slowest of a hundred, µs | Times as fast as the fastest library | Times as fast as plain Python |
| ---: | --- | ---: | ---: | ---: | ---: |
| 170 | plain Python | 10.6 (10.3 to 11.4) | 23.6 |  |  |
| 1,000 | plain Python | 18.3 (17.7 to 19.8) | 40.1 |  |  |
| 10,000 | plain Python | 68.2 (67.3 to 70.6) | 92.6 |  |  |

As fast as it goes:

| LEDs | Sender | Making, µs | Sending, µs | Sending without offload, µs | Times as fast as the fastest library, with / without offload | Times as fast as plain Python | Frames a second | CPU, µs | Packets | Bytes |
| ---: | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 170 | plain Python | 0.405 (0.4 to 0.409) | 3 (3 to 3.01) | 3.01 (3 to 3.03) |  |  | 332,901 | 3.07 | 1 | 514 |
| 1,000 | plain Python | 1.15 (1.14 to 1.16) | 8.98 (8.92 to 9.02) | 8.97 (8.95 to 9) |  |  | 111,350 | 9.2 | 3 | 3,012 |
| 10,000 | plain Python | 7.31 (7.16 to 7.56) | 62.1 (61.8 to 62.6) | 62.5 (62.3 to 62.7) |  |  | 16,096 | 64.9 | 21 | 30,084 |
| 50,000 | plain Python | 36.5 (36.3 to 36.8) | 310 (309 to 313) | 310 (310 to 312) |  |  | 3,224 | 324 | 104 | 150,416 |

At 60 frames a second, in milliseconds:

| LEDs | Sender | Between frames: median | p99 | maximum | First to last packet: median | p99 | maximum | Frames arrived whole |
| ---: | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 1,000 | plain Python | 16.666 | 16.686 | 16.780 | 0.011 | 0.019 | 0.037 | 100% |
| 10,000 | plain Python | 16.666 | 16.683 | 16.894 | 0.077 | 0.099 | 0.126 | 100% |

What a light of 1,000 LEDs shows of it:

| Network | Sender | Frames shown whole | Time with two frames mixed | LEDs wrong at the end | Last picture right after |
| --- | --- | ---: | ---: | ---: | ---: |
| none | plain Python | 100% | 0% | 0 | 0 ms |
| 1 % loss | plain Python | 95.67% | 3.12% | 0 | 0 ms |
| 0 to 10 ms delay | plain Python | 100% | 24.63% | 0 | 8 ms |

### Open Pixel Control

One call at 60 frames a second:

| LEDs | Sender | Sending, µs | Slowest of a hundred, µs | Times as fast as the fastest library | Times as fast as plain Python |
| ---: | --- | ---: | ---: | ---: | ---: |
| 170 | openpixelcontrol (C) | 23.2 (20.5 to 24.7) (2) | 37 |  |  |
| 170 | opc.py | 77.3 (73.9 to 82) (2) | 122 |  |  |
| 1,000 | openpixelcontrol (C) | 24.4 (23.4 to 27.6) (2) | 39 |  |  |
| 1,000 | opc.py | 319 (315 to 326) (2) | 371 |  |  |
| 10,000 | openpixelcontrol (C) | 27.7 (25.2 to 30) (2) | 46.7 |  |  |
| 10,000 | opc.py | 2,821 (2,755 to 2,873) (2) | 3,162 |  |  |

As fast as it goes:

| LEDs | Sender | Making, µs | Sending, µs | Sending without offload, µs | Times as fast as the fastest library, with / without offload | Times as fast as plain Python | Frames a second | CPU, µs | Packets | Bytes |
| ---: | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 170 | openpixelcontrol (C) | (1) | 9.42 (9.11 to 9.55) (2) | (2) |  |  | 106,164 | 9.25 | 2 | 514 |
| 170 | opc.py | 42.4 (41.9 to 42.9) | 47.2 (47 to 47.6) (2) | (2) |  |  | 21,202 | 47.3 | 1 | 514 |
| 1,000 | openpixelcontrol (C) | (1) | 8.6 (8.54 to 8.68) (2) | (2) |  |  | 116,239 | 8.61 | 2 | 3,004 |
| 1,000 | opc.py | 244 (243 to 248) | 250 (249 to 251) (2) | (2) |  |  | 4,002 | 252 | 1 | 3,004 |
| 10,000 | openpixelcontrol (C) | (1) | 12.5 (12.4 to 12.6) (2) | (2) |  |  | 80,308 | 12.5 | 2 | 30,004 |
| 10,000 | opc.py | 2,643 (2,630 to 2,655) | 2,648 (2,636 to 2,664) (2) | (2) |  |  | 378 | 2,704 | 1 | 30,004 |

opc.py and openpixelcontrol (C): not in the last two tables (2).

### OSC, one message for each LED

One call at 60 frames a second:

| LEDs | Sender | Sending, µs | Slowest of a hundred, µs | Times as fast as the fastest library | Times as fast as plain Python |
| ---: | --- | ---: | ---: | ---: | ---: |
| 170 | pyliblo3 | 629 (616 to 644) | 700 |  |  |
| 170 | python-osc | 1,410 (1,345 to 1,465) | 1,545 |  |  |
| 170 | oscpy | 1,483 (1,436 to 1,541) | 1,662 |  |  |
| 1,000 | pyliblo3 | 3,062 (3,002 to 3,120) | 3,202 |  |  |
| 1,000 | python-osc | 7,291 (7,239 to 7,351) | 7,480 |  |  |
| 1,000 | oscpy | 7,739 (7,641 to 7,854) | 8,060 |  |  |

As fast as it goes:

| LEDs | Sender | Making, µs | Sending, µs | Sending without offload, µs | Times as fast as the fastest library, with / without offload | Times as fast as plain Python | Frames a second | CPU, µs | Packets | Bytes |
| ---: | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 170 | pyliblo3 | (1) | 503 (499 to 505) | 501 (499 to 504) |  |  | 1,986 | 518 | 170 | 5,040 |
| 170 | python-osc | 785 (783 to 788) | 1,239 (1,235 to 1,242) | 1,247 (1,236 to 1,254) |  |  | 807 | 1,277 | 170 | 5,040 |
| 170 | oscpy | 784 (782 to 788) | 1,335 (1,329 to 1,344) | 1,334 (1,324 to 1,341) |  |  | 749 | 1,388 | 170 | 5,040 |
| 1,000 | pyliblo3 | (1) | 2,920 (2,910 to 2,939) | 2,935 (2,923 to 2,940) |  |  | 343 | 2,970 | 1,000 | 31,600 |
| 1,000 | python-osc | 4,626 (4,587 to 4,644) | 7,250 (7,215 to 7,286) | 7,273 (7,206 to 7,333) |  |  | 138 | 7,463 | 1,000 | 31,600 |
| 1,000 | oscpy | 4,646 (4,603 to 4,668) | 7,835 (7,798 to 7,884) | 7,806 (7,763 to 7,838) |  |  | 128 | 8,143 | 1,000 | 31,600 |

At 60 frames a second, in milliseconds:

| LEDs | Sender | Between frames: median | p99 | maximum | First to last packet: median | p99 | maximum | Frames arrived whole |
| ---: | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 170 | python-osc | 16.666 | 16.710 | 17.195 | 1.309 | 1.383 | 2.990 | 100% |
| 170 | pyliblo3 | 16.667 | 16.691 | 16.727 | 0.621 | 0.717 | 0.746 | 100% |
| 170 | oscpy | 16.666 | 16.706 | 18.330 | 1.409 | 1.496 | 2.344 | 100% |

What a light of 170 LEDs shows of it:

| Network | Sender | Frames shown whole | Time with two frames mixed | LEDs wrong at the end | Last picture right after |
| --- | --- | ---: | ---: | ---: | ---: |
| none | python-osc | 100% | 5.16% | 0 | 1 ms |
| none | pyliblo3 | 100% | 2.77% | 0 | 1 ms |
| none | oscpy | 100% | 6.12% | 0 | 1 ms |
| 1 % loss | python-osc | 19.11% | 60.82% | 0 | 17 ms |
| 1 % loss | pyliblo3 | 19.11% | 60.25% | 0 | 17 ms |
| 1 % loss | oscpy | 19.11% | 60.83% | 0 | 17 ms |
| 0 to 10 ms delay | python-osc | 100% | 48.49% | 0 | 11 ms |
| 0 to 10 ms delay | pyliblo3 | 100% | 46.27% | 0 | 10 ms |
| 0 to 10 ms delay | oscpy | 100% | 48.89% | 0 | 11 ms |

### OSC, one message for all LEDs

One call at 60 frames a second:

| LEDs | Sender | Sending, µs | Slowest of a hundred, µs | Times as fast as the fastest library | Times as fast as plain Python |
| ---: | --- | ---: | ---: | ---: | ---: |
| 170 | python-osc | 878 (845 to 900) | 974 |  |  |
| 1,000 | python-osc | 4,925 (4,850 to 4,984) | 9,008 |  |  |

As fast as it goes:

| LEDs | Sender | Making, µs | Sending, µs | Sending without offload, µs | Times as fast as the fastest library, with / without offload | Times as fast as plain Python | Frames a second | CPU, µs | Packets | Bytes |
| ---: | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 170 | python-osc | 725 (722 to 730) | 732 (730 to 744) | 736 (730 to 743) |  |  | 1,365 | 760 | 1 | 2,900 |
| 1,000 | python-osc | 4,926 (4,906 to 4,947) | 4,977 (4,940 to 5,026) | 4,981 (4,953 to 5,006) |  |  | 201 | 5,176 | 1 | 17,012 |

At 60 frames a second, in milliseconds:

| LEDs | Sender | Between frames: median | p99 | maximum | First to last packet: median | p99 | maximum | Frames arrived whole |
| ---: | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 170 | python-osc | 16.673 | 16.773 | 16.820 | 0.000 | 0.000 | 0.000 | 100% |

What a light of 170 LEDs shows of it:

| Network | Sender | Frames shown whole | Time with two frames mixed | LEDs wrong at the end | Last picture right after |
| --- | --- | ---: | ---: | ---: | ---: |
| none | python-osc | 100% | 0% | 0 | 1 ms |
| 1 % loss | python-osc | 98.11% | 0% | 0 | 1 ms |
| 0 to 10 ms delay | python-osc | 100% | 0% | 0 | 10 ms |

- (1) It can't make packets without sending them.
- (2) It uses TCP, over loopback, where the time has the receiving side in it. So it can't be compared with the others.
- (3) The rounds differ by too much to give a number.
- (5) The rounds differ by more than 10 %, too much to give a number.
