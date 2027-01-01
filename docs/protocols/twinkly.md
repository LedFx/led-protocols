# Twinkly

`TwinklySender` sends real-time frames to one Twinkly light over UDP.

```python
from led_protocols import TwinklySender

sender = TwinklySender(
    destination="192.0.2.10",
    version=3,  # from the light's generation and firmware
    token=bytes(8),  # the login's token, decoded from base64
    pixel_count=300,  # pixels in each frame
    source_pixels=tuple(range(250)),  # for each LED, its pixel in the frame
    channel_order=(3, 0, 1, 2),  # W, R, G, B out of an R, G, B, W frame
)
sender.send(bytes(300 * 4))
sender.set_token(bytes(range(8)))  # after a new login, on the same socket
sender.close()
```

| Argument | Default | |
| --- | --- | --- |
| `destination` | | The light: a host name, an IPv4 address or an `IPv4Address`. |
| `port` | 7777 | |
| `version` | | 1, 2 or 3, see below. |
| `token` | | 8 `bytes`. |
| `pixel_count` | | Pixels in a frame, 1 to 1,000,000. |
| `source_pixels` | | A tuple with the pixel for each LED, in the light's own order. |
| `channel_order` | | The frame's channel for each byte of an LED: `(0, 1, 2)` for an RGB light, `(3, 0, 1, 2)` for RGBW. |

`source_pixels` may name a pixel twice and leave pixels out, so a light whose LEDs are
scattered over a picture needs no other step.

A frame is an array of shape `(pixel_count, 3)` or `(pixel_count, 4)`, as many channels as
`channel_order` has, or contiguous unsigned bytes. Levels outside 0 to 255
[are clamped](../frames.md#what-becomes-of-a-level).

## Versions

The [published protocol](https://xled-docs.readthedocs.io/en/latest/protocol_details.html)
has three versions of a frame:

| `version` | Lights | Most LEDs |
| --- | --- | --- |
| 1 | Generation I | 255 |
| 2 | Generation II up to firmware 2.4.6 | 21,832 RGB or 16,374 RGBW: what fits one datagram |
| 3 | From firmware 2.4.14 | 76,800 RGB or 57,600 RGBW: 256 fragments of 900 bytes |

The light shows each fragment of version 3 as it arrives, so a frame that fails part of the
way has changed some LEDs. A frame has 200 ms to go out. After that `send` raises
[`OSError`](../errors.md).

The RGB datagrams of version 3 match a published capture of a real tree with 750 LEDs byte
for byte, and the RGBW order a published trace. Versions 1 and 2 follow the published
description only.

## What your program does

The login, the real-time mode, the pace, and noticing that somebody else took the light.

`set_token` waits for a frame that is being sent, so no frame carries two tokens. The token
stands in no `repr` and no error message.
