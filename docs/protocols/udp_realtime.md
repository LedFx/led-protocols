# UDP realtime

`UDPRealtimeSender` sends WLED's realtime UDP packets, or plain RGB as HyperHDR takes it.

```python
from led_protocols import UDPRealtimeSender

sender = UDPRealtimeSender(
    destination="192.0.2.10",
    pixel_count=100,
    packet_type="DRGB",
    timeout=2,
    minimise_traffic=True,
)
sender.send(bytes(300))  # red, green and blue for each of the 100 LEDs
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
| `keepalive_interval` | half of `timeout` | After how many seconds an equal frame is sent again. For `RGB (HyperHDR)` the default is at most 1.5, as HyperHDR goes back to its own picture after 3 seconds without a packet. |
| `rgb_order`, `white_mode` | `"RGB"`, `"None"` | See [color order and white](../colors.md). |

| `packet_type` | Most LEDs | What a packet has |
| --- | --- | --- |
| `DRGB` | 486 | All LEDs. |
| `WARLS` | 255 | The LEDs that changed, each with its number. All of them when a repeat is due. |
| `adaptive_smallest` | 255 | `WARLS` or `DRGB`, whichever is smaller for this frame. `DRGB` if they are equal. |
| `DRGBW` | 364 | All LEDs, with white. |
| `DNRGB` | 65,536 | 485 LEDs, and the number of the first. A frame has as many packets as it needs. |
| `RGB (HyperHDR)` | 500 | All LEDs, without a header. |

With more LEDs than that, the sender uses `DRGB` up to 486 LEDs and `DNRGB` above. Only
`RGB (HyperHDR)` raises `ValueError`, as HyperHDR reads none of the others.

WLED on an ESP32 reads only the first 1460 bytes of a realtime packet, and the limits keep
to that, except for `RGB (HyperHDR)`. 500 LEDs make 1500 bytes there, so keep to 486 LEDs if
WLED is what receives them. WLED takes these packets on its Hyperion port, 19446.

## Color and white

`rgb_order` counts for all packet types. Only `DRGBW` has room for white. Every other
packet, also the one that `DRGBW` falls back to for more LEDs, has the whole color in red,
green and blue. Without a `white_mode` the white in `DRGBW` is 0.

Levels outside 0 to 255 [are clamped](../frames.md#what-becomes-of-a-level).

## Frames that don't change

With `minimise_traffic` a frame equal to the last one is left out until more than
`keepalive_interval` seconds have passed. Then it is sent again with every LED, all its
packets together, so that a light that lost a packet or restarted catches up. That also
holds for `WARLS`, and for `adaptive_smallest`, which uses `DRGB` for it.

Without `minimise_traffic` every frame is sent. With `WARLS` and `adaptive_smallest` a packet
for an unchanged frame can then be without LEDs: it only keeps the light in realtime mode.

`send` returns `True` when something was sent, also if that was only a repeat, and `False`
when the frame was left out as unchanged. Its second argument, `now`, is the time in seconds
and defaults to `time.monotonic()`. If you give it, use one clock for all frames.

The first frame is always sent. After a `send` that failed, the same frame counts as new.
Frames are compared by their original values, before they become bytes, and `WARLS` finds
the changed LEDs in the same way. Equal numbers of different types are equal, and so are 0.0
and -0.0.

A frame has 200 ms to go out. After that `send` raises [`OSError`](../errors.md). `close`
sends nothing, and WLED shows the last frame until the timeout is over.
