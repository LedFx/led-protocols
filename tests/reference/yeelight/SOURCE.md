# Yeelight

- Source: the maker's [Inter-Operation Specification](https://www.yeelight.com/download/Yeelight_Inter-Operation_Spec.pdf) (SHA-256 `9f454a97`...`1586bd2`) and its [extension for UDP, R2](https://github.com/Yeelight/Yeelight-Chroma-Connector/blob/769a616b9012877baf7fa3df426b38ca6697a167/Yeelight_Inter_Operation_Spec_UDP_R2_en.pdf) (SHA-256 `42aa7bd0`...`b4c1a9`). No firmware is public.
- License: `simulator.py` is written from the documents and holds none of their text but message names. The maker's client is BSD-3-Clause. `recorder/record.py` downloads it, and only what it sent is kept here.
- Covers: the UDP session with its four tokens and the keep-alive, the connection of the music mode, and the power, brightness, color and color scene of the front and the back light.
- Checked by: `recording.json`. `recorder/record.py` compiles the maker's own [client](https://github.com/Yeelight/Yeelight-Chroma-Connector/tree/769a616b9012877baf7fa3df426b38ca6697a167) with small stand-ins for Windows, and runs it against the simulator: for three kinds of lamp, the simulator takes every message of the client, and the client takes every answer. Also by the examples in the specification.
- Leaves out: every other method, fades, notifications, answers on TCP, the limit of an ordinary TCP connection, and `set_segment_rgb` and the Cubes' `update_leds`, which are in neither document.

Five things are not specified, and come from what others measured on real lamps.
[docs/protocols/yeelight.md](../../../docs/protocols/yeelight.md#what-is-known) has the links.

- A dark color shines as brightly as a light one: only the brightness dims. The other
  reading of the specification is `dims_by_color=True`.
- More than 30 messages a second are lost.
- A token works only from the socket that asked for it.
- A session ends 40 seconds after its last keep-alive.
- One model ignores power and brightness for a second after a color: `deaf_for`.
