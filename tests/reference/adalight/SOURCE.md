# Adafruit's LEDstream sketch

- Source: https://github.com/adafruit/Adalight/blob/b9d88f8a05e5a3099e9b855cea88b3b29351652c/Arduino/LEDstream/LEDstream.pde
- License: LGPL-3.0 or later (`original/COPYING`), also for the simulator, which is a port
- Covers: the search for the magic word, the count and its checksum, the order of the bytes, and the LEDs going dark after fifteen seconds
- Checked by: `test_the_simulator_does_what_the_sketch_does`, which builds `original/LEDstream.pde` and gives both the same bytes
- Leaves out: the test pattern of the start, and the pauses when the data comes too slowly

`shim/` is ours: the few parts of an Arduino that the sketch uses. WLED reads the same protocol on its serial port. Its parser is in [the folder of WLED](../wled/SOURCE.md).
