# DDP

`DDPSender` sends to WLED and to other controllers that take the
[Distributed Display Protocol](http://www.3waylabs.com/ddp/) over UDP.

```python
from led_protocols import DDPSender

sender = DDPSender(300, destination="192.0.2.10", rgb_order="GRB")
sender.send(bytes(300))  # red, green and blue for each of the 100 LEDs
sender.close()
```

| Argument | Default | |
| --- | --- | --- |
| `channel_count` | | The size of a frame: three channels for each LED. |
| `destination` | | The light: a host name, an IPv4 address or an `IPv4Address`. |
| `port` | 4048 | |
| `destination_id` | 1 | The output at the light, 1 to 255. |
| `rgb_order` | `"RGB"` | See [color order](../colors.md). |
| `white_mode` | `"None"` | See below. |

Up to 1,431,655,765 LEDs fit the protocol's 32 bit offset, 1,073,741,823 with white.

## White LEDs

With a `white_mode` other than `None` the sender sends four channels for each LED, and the
packets say so: their data type is 0x1B in place of 0x0B. The specification has this byte as
`C R TTT SSS`: type 1 is RGB, type 3 is RGBW, and size 3 is eight bits. WLED calls the two
`DDP_TYPE_RGB24` and `DDP_TYPE_RGBW32`.

A receiver that knows no RGBW reads the channels as RGB, so its colors run into each other.
Choose white only for one that does. WLED reads RGBW over DDP from version 0.14 on. Older
ones, such as 0.13.3, always read three channels for each LED.

## Levels

Levels outside 0 to 255 [are clamped](../frames.md#what-becomes-of-a-level). They become bytes
first, and the white comes out of these bytes.

## On the wire

A frame is cut into packets of 1440 bytes, and the last one has the PUSH flag, which tells
the light to show the frame. All packets of a frame have the same sequence number. It starts
at 2 and goes around from 15 to 1. It goes up by one for each `send` with a valid frame,
also when the system then fails to send. A frame that is refused doesn't count.

A frame has 200 ms to go out. After that `send` raises [`OSError`](../errors.md).
