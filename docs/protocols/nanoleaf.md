# Nanoleaf

`NanoleafSender` streams to the panels of one Nanoleaf controller over UDP.

```python
from led_protocols import NanoleafSender

sender = NanoleafSender(
    destination="192.0.2.10",
    port=60222,
    version=2,
    panel_ids=(101, 102, 103),  # from the controller, in the order of the frame
)
sender.send(bytes(9))  # red, green and blue for each of the 3 panels
sender.close()
```

| Argument | |
| --- | --- |
| `destination` | The controller: a host name, an IPv4 address or an `IPv4Address`. |
| `port` | The port that the controller listens on. |
| `version` | The version of external control: 1 or 2. |
| `panel_ids` | A tuple of different numbers, one for each panel. |

| `version` | Most panels | IDs |
| --- | --- | --- |
| 1 | 255 | 0 to 255 |
| 2 | 8188, what fits one datagram | 0 to 65535 |

A frame has one color for each panel. Levels outside 0 to 255
[are clamped](../frames.md#what-becomes-of-a-level). Version 1 sends one frame for each panel
(`nFrames` 1), white 0 and transition 1, and version 2 white 0 and transition 0. A frame has
200 ms to go out. After that `send` raises [`OSError`](../errors.md).

The [manufacturer's API documentation](https://nanoleaf.atlassian.net/wiki/spaces/nlapid/pages/2789310530/Nanoleaf+Light+Panels+Open+API+Documentation)
(version 8, 2026-07-08) recommends at most 10 frames a second. The sender doesn't keep to
that by itself.

Your program finds the controller and its panels, and turns external control on over its HTTP
interface.

## Over HTTP

`encode_nanoleaf_anim_data(frame, version, panel_ids)` returns the `animData` text of a
custom effect, for controllers that get their frames as `PUT` requests to `/effects`. Your
program sends the request.

```python
from led_protocols.encoders import encode_nanoleaf_anim_data

text = encode_nanoleaf_anim_data(bytes([17, 34, 51]), version=1, panel_ids=(7,))
assert text == "1 7 1 17 34 51 0 0"
```

The text has the number of panels, then for each panel its ID, 1 (one frame), red, green,
blue, white 0 and transition 0, with single spaces between them. It takes the same panels,
frames and levels as `NanoleafSender`.
