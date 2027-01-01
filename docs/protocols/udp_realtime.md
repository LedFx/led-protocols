# UDP realtime

`UDPRealtimeSender` sends WLED's realtime UDP packets, or plain RGB as HyperHDR takes it.

```python
import time

from led_protocols import UDPRealtimeSender

sender = UDPRealtimeSender(
    destination="192.0.2.10",
    pixel_count=100,
    packet_type="DRGB",
    timeout=2,
    minimise_traffic=True,
)
sender.send(bytes(300), now=time.monotonic())
sender.close()
```

| Argument | Default | |
| --- | --- | --- |
| `destination` | | The light: a host name, an IPv4 address or an `IPv4Address`. |
| `port` | 21324 | |
| `pixel_count` | | LEDs in a frame, 1 to 65,536. |
| `packet_type` | | See below. |
| `timeout` | | 1 to 255 seconds. WLED goes back to its own effect when it gets no packet for that long. |
| `minimise_traffic` | | Whether to leave out a frame that is equal to the last one. |
| `keepalive_interval` | half of `timeout` | After how many seconds an equal frame is sent again. |
| `rgb_order`, `white_mode` | `"RGB"`, `"None"` | See [color order and white](../colors.md). |

| `packet_type` | Most LEDs | What a packet has |
| --- | --- | --- |
| `DRGB` | 486 | All LEDs. |
| `WARLS` | 255 | Only the LEDs that changed, each with its number. |
| `adaptive_smallest` | 255 | `WARLS` or `DRGB`, whichever is smaller for this frame. `DRGB` if they are equal. |
| `DRGBW` | 364 | All LEDs, with white. |
| `DNRGB` | 65,536 | 485 LEDs, and the number of the first. A frame has as many packets as it needs. |
| `RGB (HyperHDR)` | 500 | All LEDs, without a header. |

With more LEDs than that, the sender uses `DRGB` up to 486 LEDs and `DNRGB` above.

WLED on an ESP32 reads only the first 1460 bytes of a realtime packet, and the limits keep
to that, except for `RGB (HyperHDR)`. 500 LEDs make 1500 bytes there, so keep to 486 LEDs if
WLED is what receives them. WLED takes these packets on its Hyperion port, 19446.

## Color and white

`rgb_order` counts for all packet types. Only `DRGBW` has room for white. Every other
packet, also the one that `DRGBW` falls back to for more LEDs, has the whole color in red,
green and blue. Without a `white_mode` the white in `DRGBW` is 0.

Levels outside 0 to 255 [wrap](../frames.md#what-becomes-of-a-level).

## Frames that don't change

With `minimise_traffic` a frame equal to the last one is sent again only once more than
`keepalive_interval` seconds have passed, all its packets together. `now` is the time in
seconds from a clock that never goes back, such as `time.monotonic()`.

The first frame is always sent. After a `send` that failed, the same frame counts as new.
Frames are compared by their original values, before they become bytes, and `WARLS` finds
the changed LEDs in the same way. Equal numbers of different types are equal, and so are 0.0
and -0.0.

A frame has 200 ms to go out. After that `send` raises [`OSError`](../errors.md). `close`
sends nothing, and WLED shows the last frame until the timeout is over.
