# Moving to 0.13

Version 0.13 makes all senders work alike. Old names are gone, without a transition, so a program
for 0.12 needs these changes. What goes out is the same as before, except where this page says so.

## Levels

[One rule](frames.md#what-becomes-of-a-level) for every protocol: a level outside 0 to 255 becomes
0 or 255. Levels inside are sent as before.

| | -1, 300 and infinity in 0.12 | In 0.13 |
| --- | --- | --- |
| DDP, Art-Net, UDP realtime, Adalight, Govee, OpenRGB, `RGBGather` | -1 was 255, 300 was 44, infinity raised `ValueError` | 0, 255, 255 |
| E1.31, Hue | all three raised `ValueError`, or `OverflowError` for infinity with Hue | 0, 255, 255 |
| OPC, LIFX, Nanoleaf, Twinkly | 0, 255, and `ValueError` or `OverflowError` for infinity | 0, 255, 255 |
| OSC | -0.0039, 1.176, and `ValueError` for infinity | 0.0, 1.0, 1.0 |

AWA, DMX USB Pro, WiZ and Yeelight are new in 0.13 and have the same rule.

- If your program counted on 256 being 0 again, take the level modulo 256 yourself:
  `frame % 256`.
- No sender raises `OverflowError` any more. NaN raises `ValueError` everywhere, as before.

## DDP and Open Pixel Control

```python
from led_protocols import DDPSender

# 0.12: DDPSender(300, destination="192.0.2.10", rgb_order="GRB", white_mode="Accurate")
light = DDPSender("192.0.2.10", 100, color_order="GRB", white_mode="accurate")
light.send(bytes(300))
light.close()
```

| 0.12 | 0.13 |
| --- | --- |
| `DDPSender(channel_count, destination=...)` | `DDPSender(host, pixel_count)`: LEDs, no longer channels |
| `OPCSender(pixel_count, destination=...)` | `OPCSender(host, pixel_count)` |
| `rgb_order` | `color_order` |
| `white_mode="None"` | `white_mode=None`, without quotes |
| `"Zero"`, `"Brighter"`, `"Accurate"` | `"zero"`, `"brighter"`, `"accurate"` |
| `sender.channel_count` | `sender.pixel_count`, LEDs |
| `send` gave nothing | it gives `True` |
| `led_protocols.packet_senders` | `led_protocols` |

A call in the old way raises `TypeError`. Be careful with the count, which was three times as large:
`DDPSender(host, 300)` is for 300 LEDs, and refuses the frames of 100.

A DDP frame is now whole LEDs. The new `with`, `service()`, `close(blackout=True)` and
`white_mode="given"` are on the [page on senders](senders.md) and the
[page on DDP](protocols/ddp.md#white-leds).
