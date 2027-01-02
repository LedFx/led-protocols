# Twinkly

`TwinklySender` sends real-time frames to one Twinkly light over UDP.

```python
from led_protocols import TwinklySender

token = bytes(8)  # the login's, decoded from base64

with TwinklySender("192.0.2.10", 250, token=token, led_profile="RGBW") as light:
    light.send(bytes(250 * 4))  # red, green, blue and white for each of the 250 LEDs
    light.set_token(bytes(range(8)))  # after a new login, on the same socket
```

It is used [like every sender](../senders.md).

| Argument | Default | |
| --- | --- | --- |
| `host` | | The light: a host name, an IPv4 address or an `IPv4Address`. |
| `pixel_count` | | The LEDs in a frame, 1 to 1,000,000. |
| `token` | | 8 `bytes`. |
| `version` | 3 | 1, 2 or 3, see below. |
| `port` | 7777 | |
| `led_profile` | `"RGB"` | `"RGB"` or `"RGBW"`, see below. |
| `source_pixels` | `None` | A tuple with the frame's LED for each LED of the light, along its cable. `None` is the frame as it is. |

`source_pixels` may name an LED twice and leave some out, so a light whose LEDs are
scattered over a picture needs no other step:

```python
from led_protocols import TwinklySender

# 4 LEDs, which hang in the corners of a picture of 16 by 16.
corners = (0, 15, 240, 255)
light = TwinklySender("192.0.2.10", 256, token=bytes(8), source_pixels=corners)
light.send(bytes(256 * 3))
light.close()
```

## The kind of LEDs

Pass the `led_profile` that the light gives in its answer to `GET /xled/v1/gestalt`. The default is
wrong for a light with white LEDs, which reports `"RGBW"`. A frame then has four values for each
LED, red, green, blue and white, and an array the shape `(pixel_count, 4)`. The light gets the
white first, as the published description has it.

Lights without red, green and blue LEDs, such as `"AWW"`, are not supported.

Levels outside 0 to 255 [are clamped](../frames.md#what-becomes-of-a-level).

## Versions

The [published protocol](https://xled-docs.readthedocs.io/en/latest/protocol_details.html)
has three versions of a frame:

| `version` | Lights | Most LEDs |
| --- | --- | --- |
| 1 | Generation I | 255 |
| 2 | Generation II up to firmware 2.4.6 | 21,832 RGB or 16,374 RGBW: what fits one datagram |
| 3 | Generation II from firmware 2.4.14 | 76,800 RGB or 57,600 RGBW: 256 fragments of 900 bytes |

So the default is wrong for generation I and for older firmware. The light gives the version of its
firmware in its answer to `GET /xled/v1/fw/version`.

The light shows each fragment of version 3 as it arrives, so a frame that fails part of the
way has changed some LEDs. A frame has 200 ms to go out. After that `send` raises
[`OSError`](../errors.md).

The RGB datagrams of version 3 match a published capture of a real tree with 750 LEDs byte
for byte, and the RGBW order a published trace. Versions 1 and 2 follow the published
description only.

## Keeping the light awake

A light leaves its real-time mode, and shows its own effect, "after some time without any UDP
datagrams". The description doesn't say how long that is. `service_interval` is 1 second, which is
our choice: call `service()` that often, and
[a picture stays](../senders.md#a-picture-that-stands-still). After a `send` that failed part of the
way `service()` sends that frame.

## What your program does

The login, the real-time mode, the pace, and noticing that somebody else took the light.

`set_token` waits for a frame that is being sent, so no frame carries two tokens. The token
stands in no `repr` and no error message.
