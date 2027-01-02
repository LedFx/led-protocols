# How every sender works

```python
from led_protocols import DDPSender

with DDPSender("192.0.2.10", 100) as light:
    light.send(bytes(300))  # red, green and blue for each of the 100 LEDs
```

So far this holds for [`ArtNetSender`](protocols/artnet.md), [`DDPSender`](protocols/ddp.md),
[`E131Sender`](protocols/e131.md), [`OPCSender`](protocols/opc.md),
[`OSCSender`](protocols/osc.md) and [`UDPRealtimeSender`](protocols/udp_realtime.md), and but for
`pixel_count` and `send` for the [shared senders](shared_universes.md).
The pages of the other protocols say how those work.

The light's address comes first, a host name, an IPv4 address or an `IPv4Address`, and then the
number of LEDs. All other settings have names and defaults. `led_protocols.Sender` is the type of
them all.

| | |
| --- | --- |
| `send(frame)` | Sends a [frame](frames.md). Gives `True` if something went out, and `False` if the sender left the frame out as unchanged. |
| `connect(timeout=5.0)` | Opens the way to the light. `with` does it, and so does the first `send`. Only a protocol with a session waits for the light, for `timeout` seconds at most. |
| `service()` | Sends the newest frame again if that is due. See below. |
| `service_interval` | How often to call `service()` at least, in seconds, or `None` if never. |
| `close(blackout=False)` | Ends the sender for good. `with` does it. The light keeps what it shows, but sACN [ends its stream](protocols/e131.md#synchronization-discovery-and-the-end). |
| `connected`, `closed` | |
| `pixel_count` | The LEDs in a frame. |

## A picture that stands still

Some lights go back to their own effect if nothing comes for a while. If your program has no new
frame, call `service()` every `service_interval` seconds, or more often:

```python
import time

from led_protocols import DDPSender

with DDPSender("192.0.2.10", 100) as light:
    light.send(bytes([255, 0, 0]) * 100)
    for _ in range(3):
        time.sleep(light.service_interval or 1)
        light.service()
```

It sends the newest frame that you gave to `send`, and only if none went out for four fifths of
`service_interval`: so a call that comes a little early is not in vain. If that
frame could not go out, because `send` raised an `OSError`, `service` tries again at once. A frame
that `send` refused with a `ValueError` doesn't count. Before the first frame and after `close()`
`service` does nothing. It raises [the errors of `send`](errors.md).

## Dark at the end

`close(blackout=True)` first sends one frame with all LEDs off. If the light is gone it gives up
without an error. UDP has no answer, so the frame can get lost.

After `close`, `send` and `connect` raise `RuntimeError`. A second `close` does nothing.
