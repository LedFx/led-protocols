# DDP

`DDPSender` sends to WLED and to other controllers that take the
[Distributed Display Protocol](http://www.3waylabs.com/ddp/) over UDP.

```python
from led_protocols import DDPSender

with DDPSender("192.0.2.10", 100, color_order="GRB") as light:
    light.send(bytes(300))  # red, green and blue for each of the 100 LEDs
```

It is used [like every sender](../senders.md).

| Argument | Default | |
| --- | --- | --- |
| `host` | | The light: a host name, an IPv4 address or an `IPv4Address`. |
| `pixel_count` | | The LEDs in a frame. |
| `port` | 4048 | |
| `destination_id` | 1 | The output at the light, 1 to 255. |
| `color_order` | `"RGB"` | See [color order](../colors.md). |
| `white_mode` | `None` | See below. |

Up to 1,431,655,765 LEDs fit the protocol's 32 bit offset, 1,073,741,823 with white.

An array can have any shape with the right number of values.

## Keeping the light awake

DDP's description names no time after which a light lets go. WLED's code goes back to its own
effect 2.5 seconds after the last frame. `service_interval` is 0.8 seconds: call `service()` that often, and
[a picture stays](../senders.md#a-picture-that-stands-still), also if one of its repeats gets lost.

## White LEDs

With a `white_mode` the sender sends four channels for each LED, and the packets say so: their
data type is 0x1B in place of 0x0B. `"zero"`, `"brighter"` and `"accurate"` are those of the
[page on colors](../colors.md). With `"given"` a frame has four values for each LED: red, green,
blue and white.

The specification has the data type as `C R TTT SSS`: type 1 is RGB, type 3 is RGBW, and size 3
is eight bits. WLED calls the two `DDP_TYPE_RGB24` and `DDP_TYPE_RGBW32`.

A receiver that knows no RGBW reads the channels as RGB, so its colors run into each other.
Choose white only for one that does. WLED reads RGBW over DDP from version 0.14 on. Older
ones, such as 0.13.3, always read three channels for each LED.

## Levels

Levels outside 0 to 255 [are clamped](../frames.md#what-becomes-of-a-level). They become bytes
first, and the white comes out of these bytes.

## On the wire

A frame is cut into packets of 1440 bytes, and the last one has the PUSH flag, which tells
the light to show the frame. All packets of a frame have the same sequence number, where DDP's
description counts every packet. It starts
at 2 and goes around from 15 to 1. It goes up by one for each `send` with a valid frame,
also when the system then fails to send, and for each frame that `service` repeats. A frame that
is refused doesn't count.

A frame has 200 ms to go out. After that `send` raises [`OSError`](../errors.md).

## Sources

- 3waylabs' [description of DDP](http://www.3waylabs.com/ddp/), as updated on 5 September 2022: the
  header, the data types, the sequence numbers, the PUSH flag, the port and 1440 bytes in a packet.
- WLED's code, for the 2.5 seconds and for white: [16.1.0](https://github.com/wled/WLED/blob/3104d5cc867b157d5836928af32085ca66786e32/wled00/e131.cpp), and the first with
  RGBW, [0.14.0](https://github.com/wled/WLED/blob/3847bfc41aa66af8b7268f685e53429109d8baae/wled00/e131.cpp),
  beside [0.13.3](https://github.com/wled/WLED/blob/102a28aef49371a989fcfb35966cd2133d609a55/wled00/e131.cpp).
  The tests have a [simulator](../../tests/reference/wled/SOURCE.md) of 16.1.0.
