# LIFX

`LifxSender` sends frames to one LIFX strip or tile device over UDP. A strip must support
extended multizone messages. Single bulbs are not supported.

```python
from led_protocols import LifxSender

sender = LifxSender(
    destination="192.0.2.10",
    serial=bytes.fromhex("d073d5010203"),
    source=0x12345678,  # any number above 1, chosen at random
    tile_size=(8, 8),  # or None for a strip
    pixel_count=128,  # pixels in each frame
    source_pixels=tuple(range(128)),  # for each LED, its pixel in the frame
)
if not sender.send(bytes(128 * 3)):
    print("The light is behind: this frame was dropped.")
sender.close()
```

| Argument | Default | |
| --- | --- | --- |
| `destination` | | The light: a host name, an IPv4 address or an `IPv4Address`. |
| `port` | 56700 | |
| `serial` | | The light's 6 bytes. |
| `source` | | A number that names this sender to the light, 2 to 4,294,967,295. |
| `tile_size` | | `(width, height)` of each tile, up to 64 by 255, or `None` for a strip. |
| `pixel_count` | | Pixels in a frame, 1 to 1,000,000. |
| `source_pixels` | | A tuple with the pixel for each LED, or `None` for an LED that stays dark. |

`source_pixels` has the LEDs in the light's own order, tile by tile and row by row. It may
name a pixel twice and leave pixels out, so a chain of turned tiles needs no other step. A
strip has at most 65,535 zones, and a chain at most 255 tiles, all of the same size.

## Pace

The light acknowledges one packet of each frame. While two frames of the last second wait
for that, `send` drops the frame and returns `False`. So a light that falls behind shows the
newest frame instead of a queue of old ones, and one that never answers gets two frames a
second.

A frame has 200 ms to go out. After that `send` raises [`OSError`](../errors.md).

## Levels and packets

Levels outside 0 to 255 [are clamped](../frames.md#what-becomes-of-a-level). Colors go out as
hue, saturation and brightness at 3500 kelvin, without a fade.

A strip gets `SetExtendedColorZones`, with 82 zones each. A tile of up to 64 pixels gets one
`Set64`. A larger one, such as a Ceiling, is drawn out of sight in several and shown by
`CopyFrameBuffer`.

The packets and the pace are those of
[lifx-async](https://github.com/Djelibeybi/lifx-async) 7.11.2. The tests compare the packets
with recorded ones, and the colors with the
[maker's description](https://lan.developer.lifx.com/docs/representing-color-with-hsbk).

Your program finds the light and its layout, and turns it on.
