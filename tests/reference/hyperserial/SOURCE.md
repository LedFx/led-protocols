# A HyperSerial board and its strip, for AWA

- Source: the firmware of three boards: the [ESP32](https://github.com/awawa-dev/HyperSerialESP32/tree/4e851a8e07e0c3639ade12d8c2b0ad3020e1fe47), the [ESP8266](https://github.com/awawa-dev/HyperSerialEsp8266/tree/9a3cec79856a396f1900a941349f249a00db238f) and the [Pico](https://github.com/awawa-dev/HyperSerialPico/tree/d71669a58c77cd2efa21fe110ff9491667e7d28c)
- License: MIT (`original/LICENSE`). The LED drivers of the ESPs are in NeoPixelBus (LGPL-3.0), of which nothing is copied here.
- Covers: the headers `Awa`, `AwA` and `AWa`, the three check bytes, at most 4096 LEDs, white from RGB with its calibration, the hello, and the order in which each firmware sends the channels to its strip
- Checked by: the firmware itself, built for this computer without a change. `recording.json` has what all three boards did with each of their five strips. The tests also build the ESP32's own code and compare it with the simulator on broken streams.
- Leaves out: time. The real board waits until the strip is free and drops a frame if the next one comes first, and an ESP8266 gives up a frame that stops for 3 seconds. Two strips on one board and the relay are left out too, and so are the statistics that follow the hello and the goodbye.

`original/` is the ESP32's firmware, where only the blanks at the ends of lines and files differ from the source. `shim/` is ours: `main.cpp` takes a firmware's own `main.cpp` as it is, and the other files are in place of the hardware.

`record.py` makes `recording.json` and `original/` again, from the sources at these commits and the NeoPixelBus that each firmware names. Its `frame()` makes the frames as HyperHDR sends them. How HyperHDR takes colors itself is in [a folder of its own](../hyperhdr/SOURCE.md).
