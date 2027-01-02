# A DMX node for LEDs: rpidmx512

- Source: https://github.com/vanvught/rpidmx512/tree/f734c20cb2ef9ea3206a3124a0361b49606dd217 (`lib-artnet/src/node/artnetnode.cpp`, `lib-e131/src/node/e131bridge.cpp`, `lib-dmxnode/include/dmxnodedata.h`)
- License: MIT, Copyright (c) 2016-2026 Arjan van Vught
- Covers: ArtDmx with ArtSync, and E1.31 data with its synchronization, sequence numbers, priorities, preview and terminated streams. Two sources for a universe, and the timeouts of both protocols.
- Checked by: `art_net.bin` and `sacn.bin`, over a thousand packets and pauses each, and in the `.txt` files what the node's own code showed after each of them. `record.py` made them: it builds that code with `record.cpp` in place of the hardware. The packets are its own, after the tables of the specifications.
- Leaves out: lowest takes precedence, RDM, DMX input, ArtAddress, ArtPoll, the failsafe colors, and what the pixel driver does after the sync

The specifications are [Art-Net 4](https://art-net.org.uk/downloads/art-net.pdf) and [ANSI E1.31-2018](https://tsp.esta.org/tsp/documents/published_docs.php), which that of 2025 replaced. OLA and ESPixelStick, which this library is also used with, ignore both sync packets, as WLED does.

A universe has 170 LEDs of three channels or 128 of four, as in the node's `lib-pixeldmx`.

Where a packet is shorter than its header says, the node reads what was there before. The recording and the simulator have zeros there. The node also doesn't look at the start code of E1.31, and it would write more than 512 slots behind its buffer, which the simulator refuses.
