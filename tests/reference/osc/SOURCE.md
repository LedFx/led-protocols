# An OSC server

- Source: https://opensoundcontrol.stanford.edu/spec-1_0.html, version 1.0 of 26 March 2002, and its examples at https://opensoundcontrol.stanford.edu/spec-1_0-examples.html
- License: CC BY, Matt Wright, and it is no part of these files but for the examples in the test
- Covers: messages and bundles, strings, all types of the specification and most of its optional ones, arrays, and address patterns
- Checked by: the examples of the specification, byte by byte, in `test_the_simulator_reads_the_examples_of_the_specification`
- Leaves out: waiting for the time of a bundle, and the optional types for infinity, MIDI, colors and single characters

The specification has only ASCII in its strings. With `encoding="utf-8"` the server takes more, as [python-osc](https://github.com/attwad/python-osc/blob/8492eef64e15ff78bbf7a877e6d0e6b5194de483/pythonosc/parsing/osc_types.py) does in `get_string` (public domain, under the Unlicense).

Each address that a test names has one method. It keeps the arguments of its last message, and the server shows them as levels of LEDs, 1.0 being full. The specification knows nothing of LEDs, so this is how LedFx's users read them.

Arrays are optional in version 1.0. A server that doesn't know them has to drop the whole message. So "one" and "all" need a server with arrays.
