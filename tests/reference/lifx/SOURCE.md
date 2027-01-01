# LIFX strips and tiles

- Source: https://github.com/Djelibeybi/lifx-emulator/tree/4c2dc2ccfbfef17232568ecc37b27d009d5febbe (`packages/lifx-emulator-core/src/lifx_emulator`), and the maker's list of messages at https://github.com/LIFX/public-protocol/blob/9289015784bd338a546ce4fe67daa1df0b2abfcd/protocol.yml
- License: UPL-1.0, Copyright (c) 2025 Avi Miller (lifx-emulator and lifx-async), which goes into a GPL-3.0 project
- Covers: the header, the serial, acknowledgements, colors for the zones of a strip, and for tiles of up to 64 pixels and larger ones with their second buffer
- Checked by: the frames that lifx-async 7.11.2 makes, in the `.bin` files, in `test_the_simulator_shows_what_lifx_async_sends`
- Leaves out: fades, effects, power, the answers to questions, and how often a light takes a frame

The maker's [description](https://lan.developer.lifx.com/docs/packet-contents) has the same messages.

`strip-100.bin` and its like have the datagrams of one frame, one after the other. They were made on 23 December 2026 with Python 3.12: `MultiZonePacketGenerator(100)` and `(300)`, and `MatrixPacketGenerator(2, 8, 8)`, `(1, 16, 8)`, `(2, 16, 8)` and `(1, 5, 6)` of `lifx.animation`, with `create_templates(source=0x12345678, target=d073d5010203)`, the acknowledgement flag on `probe_template_index`, `update_colors`, and sequence numbers from 0. That is what its `Animator` sends. Channel i of the frame is `i * 89 % 256`, as hue, saturation and brightness from LedFx's `numpy_rgb_to_hsbk`.
