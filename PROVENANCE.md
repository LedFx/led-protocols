# Source provenance

The initial commit is the byte-for-byte `packages/ledfx-senders` subtree of
[LedFx/LedFx c5c88522](https://github.com/LedFx/LedFx/commit/c5c88522).
It contains the independently reviewed Task 6 E1.31 library, tests and fixtures.
The package was named `ledfx-senders` until version 0.11.0.
DDP/OPC work in progress was excluded from that historical extraction baseline.
The current repository subsequently added DDP/OPC, Art-Net, stateful senders,
Nanoleaf, vendor encoders, Hue, Twinkly and LIFX as independently reviewed changes. The
Twinkly sender is written from the published protocol description; it holds no
code of another project. The LIFX sender follows the packets and the pacing of
lifx-async 7.11.2 (UPL-1.0) and holds none of its code; recorded packets of it
are test fixtures. The Yeelight sender is written from the maker's published
specification and what the maker's own client (BSD-3-Clause) sends; it holds no
code of either. The AWA encoder follows HyperHDR (MIT) and holds none of its
code. The tests run the HyperSerial firmware for the ESP32 (MIT), of which a copy
is in `tests/reference/hyperserial/original`. The WiZ sender follows the packets of pywizlight (MIT) and what
owners reported of their lamps, and holds no code of another project.

## Licenses

The library is under `MIT OR Apache-2.0`. Versions up to 0.12.0 are under GPL-3.0, and stay so. For
the change two functions were written anew.

These folders of `tests/reference/` have code of others, or a port of it, under its own license:

| Folder | License |
| --- | --- |
| `adalight` | LGPL-3.0 or later |
| `dmx_node` | MIT |
| `hue` | Apache-2.0 |
| `hyperhdr` | MIT |
| `hyperserial` | MIT |
| `lifx` | UPL-1.0 |
| `opc` | Apache-2.0 |
| `openrgb` | GPL-2.0 or later |
| `twinkly` | MIT |
| `wled` | EUPL-1.2 or later, and `ESPAsyncE131`'s own terms |

Each folder's `SOURCE.md` names the source and its authors. Nothing of `tests/` is in a wheel. The
source distribution leaves out `adalight`, `openrgb` and `wled`, and the tests that import them.

## Measurements

The original performance measurements and raw evidence remain in
[LedFx tools/benchmarks/native-e131](https://github.com/LedFx/LedFx/tree/c5c88522/tools/benchmarks/native-e131).
That link is an immutable historical commit, not a current application packaging
or evidence-storage requirement. Those manifests identify the actual pre-extraction binaries and source hashes;
repository extraction is not a new performance measurement or kernel change.
