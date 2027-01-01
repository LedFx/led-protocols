# WLED 16.1.0

- Source: https://github.com/wled/WLED/tree/3104d5cc867b157d5836928af32085ca66786e32/wled00 (`udp.cpp`, `e131.cpp`, `wled_serial.cpp`, `src/dependencies/e131`)
- License: EUPL-1.2 or later, whose appendix names GPL-3.0 as a compatible license (`original/LICENSE`). `ESPAsyncE131` is free to use in any way with credit to Shelby Merrick and Daniel Kulp.
- Covers: DDP, E1.31, Art-Net, and UDP realtime on ports 21324 (WARLS, DRGB, DRGBW, DNRGB, DNRGBW) and 19446 (raw RGB): the realtime lock and its timeout, sequence numbers, priorities, DMX modes that address LEDs or color all of them, the first universe and channel, and what it ignores. Adalight and TPM2 on the serial port
- Checked by: `test_the_simulator_does_what_wled_does`, which builds WLED's own files and gives both the same packets, whole and damaged
- Leaves out: effects and presets by DMX, TPM2.NET, the notifier, the text API, ArtPoll's answer, the other commands of the serial port, the realtime override, the main segment only, LED maps, gamma and brightness limits

`original/` holds WLED's files, unchanged but for spaces at the ends of lines. `udp_realtime.cpp` has the lines of `udp.cpp` that it names. `shim/` is ours: the little that these files need of Arduino and of the rest of WLED, and a program that feeds them packets.

Where WLED 16.1.0 reads behind the end of a short packet, both the shim and the simulator have zeros there. Its later versions check the length.

The limit of 1460 bytes for a datagram on the UDP ports is that of [WiFiUdp.cpp](https://github.com/espressif/arduino-esp32/blob/2.0.17/libraries/WiFi/src/WiFiUdp.cpp) in arduino-esp32, with which WLED is built.
