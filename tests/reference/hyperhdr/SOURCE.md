# HyperHDR's raw UDP server

- Source: https://github.com/awawa-dev/HyperHDR/blob/56912d746cebd3c7fa78186991574758554cce7c/sources/base/RawUdpServer.cpp
- License: MIT, Copyright (c) 2020-2026 awawa-dev
- Covers: `readPendingDatagrams()` and `dataTimeout()`: the lengths it takes, the LEDs of a datagram, and the three seconds after which it gives the LEDs back
- Checked by: reading it side by side, since the original needs Qt. The function has one condition and one loop.
- Leaves out: priorities among several inputs, and what HyperHDR does with the colors afterwards
