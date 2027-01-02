# UDP realtime

`UDPRealtimeSender` sends WLED's realtime UDP packets, or plain RGB as HyperHDR takes it.

```python
from led_protocols import UDPRealtimeSender

with UDPRealtimeSender("192.0.2.10", 100) as light:
    light.send(bytes(300))  # red, green and blue for each of the 100 LEDs
```

It is used [like every sender](../senders.md).

| Argument | Default | |
| --- | --- | --- |
| `host` | | The light: a host name, an IPv4 address or an `IPv4Address`. |
| `pixel_count` | | LEDs in a frame, 1 to 65,536. |
| `port` | 21324 | |
| `packet_type` | `"DNRGB"` | See below. |
| `timeout` | 2 | 1 to 255 seconds. WLED goes back to its own effect when it gets no packet for that long. With 255 it never does. |
| `skip_unchanged` | `True` | Whether to leave out a frame that is equal to the last one. |
| `keepalive_interval` | a third of `timeout` | After how many seconds an equal frame is sent again, [see below](#frames-that-dont-change). For `RGB (HyperHDR)` the default is at most 0.83, as HyperHDR goes back to its own picture after 3 seconds without a packet, and WLED after 2.5. |
| `color_order`, `white_mode` | `"RGB"`, `None` | See [color order and white](../colors.md). |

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

WLED on an ESP32 reads only the first 1460 bytes of a realtime packet. WLED's documentation doesn't
say so, the code of its UDP library does. The limits keep
to that, except for `RGB (HyperHDR)`. 500 LEDs make 1500 bytes there, so keep to 486 LEDs if
WLED is what receives them. WLED takes these packets on its Hyperion port, 19446.

## Color and white

`color_order` counts for all packet types. Only `DRGBW` has room for white. Every other
packet, also the one that `DRGBW` falls back to for more LEDs, has the whole color in red,
green and blue. Without a `white_mode` the white in `DRGBW` is 0.

With `white_mode="given"` a frame has four values for each LED: red, green, blue and white. Only
`DRGBW` with at most 364 LEDs takes it, anything else raises `ValueError`.

Levels outside 0 to 255 [are clamped](../frames.md#what-becomes-of-a-level).

## Frames that don't change

With `skip_unchanged` a frame equal to the last one is left out until
`keepalive_interval` seconds have passed. Then it is sent again with every LED, all its
packets together, so that a light that lost a packet or restarted catches up. That also
holds for `WARLS`, and for `adaptive_smallest`, which uses `DRGB` for it.

Without `skip_unchanged` every frame is sent. With `WARLS` and `adaptive_smallest` a packet
for an unchanged frame can then be without LEDs: it only keeps the light in realtime mode.

`send` returns `True` when something was sent, also if that was only a repeat, and `False`
when the frame was left out as unchanged.

If your program has no new frame, call [`service()`](../senders.md#a-picture-that-stands-still)
every `service_interval` seconds, which is `keepalive_interval`. It sends what an equal frame would
send, and does so after four fifths of that time already, as a call can come a little early.

With the default one repeat may get lost: if `service()` comes up to 5% late, the next one arrives
before the `timeout` is over. Of `timeout=1` only 0.03 seconds are left then, and a Wi-Fi network
can take longer than that. So give 2 seconds or more, or a `keepalive_interval` of 0.25. If you
give a longer `keepalive_interval` than the default, a single lost packet can let the light go.

The first frame is always sent. After a `send` that failed, every frame counts as new.
Frames are compared by their original values, before they become bytes, and `WARLS` finds
the changed LEDs in the same way. Equal numbers of different types are equal, and so are 0.0
and -0.0.

A frame has 200 ms to go out. After that `send` raises [`OSError`](../errors.md). After `close`
WLED shows the last frame until the timeout is over.

## Sources

- WLED's [documentation of UDP realtime](https://kno.wled.ge/interfaces/udp-realtime/), which has no
  version, as it was on 2 January 2027: the packets, the port and the timeout.
- [WLED](https://github.com/wled/WLED/blob/3104d5cc867b157d5836928af32085ca66786e32/wled00/udp.cpp) 16.1.0: what it does with them, and its Hyperion port. The 1460 bytes are
  in [WiFiUdp.cpp](https://github.com/espressif/arduino-esp32/blob/5e19e086c43d0fa5e5a596497ff8f11a0a43f6c2/libraries/WiFi/src/WiFiUdp.cpp)
  of arduino-esp32 2.0.17. The tests have a [simulator](../../tests/reference/wled/SOURCE.md).
- HyperHDR's [server for raw UDP](https://github.com/awawa-dev/HyperHDR/blob/56912d746cebd3c7fa78186991574758554cce7c/sources/base/RawUdpServer.cpp):
  500 LEDs and 3 seconds. These are known from its code only. The tests have a
  [simulator](../../tests/reference/hyperhdr/SOURCE.md) of it too.
