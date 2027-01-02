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

## UDP realtime and OSC

```python
from led_protocols import OSCSender, UDPRealtimeSender

# 0.12: UDPRealtimeSender(destination="192.0.2.10", pixel_count=100, packet_type="DRGB",
#           timeout=2, minimise_traffic=True, rgb_order="GRB")
light = UDPRealtimeSender("192.0.2.10", 100, packet_type="DRGB", color_order="GRB")
light.send(bytes(300))
light.close()

# 0.12: OSCSender(destination="192.0.2.10", pixel_count=100, path="/led/{address}",
#           send_type="Three_Arguments")
lights = OSCSender("192.0.2.10", 100, "/led/{address}", arguments="three")
lights.send(bytes(300))
lights.close()
```

| 0.12 | 0.13 |
| --- | --- |
| `UDPRealtimeSender(destination=..., pixel_count=...)` | `UDPRealtimeSender(host, pixel_count)` |
| `packet_type`, `timeout` had to be given | `"DNRGB"` and 2 if they are not |
| `minimise_traffic`, had to be given | `skip_unchanged`, `True` if it is not given |
| `rgb_order`, `white_mode` | `color_order`, `white_mode` as in the table for DDP |
| `OSCSender(destination=..., pixel_count=..., path=...)` | `OSCSender(host, pixel_count, path)` |
| `send_type="One_Argument"`, `"Three_Arguments"` | `arguments="one"`, `"three"` |
| `send_type="Three_Addresses"`, `"All_To_One"` | `arguments="three_addresses"`, `"all"` |
| `starting_addr` | `first_address` |
| `sender.send(frame, now)` | `sender.send(frame)`: the sender has a clock of its own |
| `sender.channel_count` | `sender.pixel_count`, LEDs |

`OSCSender` sends three arguments and the path `/led/{address}` unless you say something else. It now
sends an equal frame again after 1 second. `keepalive_interval=None` is as before: never.

## Layouts for Art-Net and sACN

```python
from led_protocols.artnet import ArtNetLayout
from led_protocols.e131 import E131Layout

# 0.12: ArtNetLayout(pixel_count=100, packet_size=512, dmx_start_address=10, white_mode="Zero")
art_net = ArtNetLayout(100, universe_size=512, start_channel=10, white_mode="zero")
# 0.12: ChannelLayout(300, 1, 512, channel_offset=9)
sacn = E131Layout(100, universe_size=512, start_channel=10)
assert sacn.channel_positions == range(521, 821)
```

| 0.12 | 0.13 |
| --- | --- |
| `ArtNetLayout(pixel_count=...)` | `ArtNetLayout(pixel_count)`: the count needs no name |
| `packet_size` | `universe_size` |
| `dmx_start_address` | `start_channel` |
| `ChannelLayout(channel_count, universe, universe_size, channel_offset)` | `E131Layout(pixel_count)`: LEDs, no longer channels. The others have names |
| `channel_offset=9` | `start_channel=10`: it counts from 1 |
| `rgb_order`, `white_mode` | `color_order`, `white_mode` as in the table for DDP |
| `ArtNetPart`, `E131Part` | `led_protocols.sharing.Part` |
| `led_protocols.e131_buffer` | none |

For channels that are not whole LEDs there is
[`add_universe`](shared_universes.md#channels-that-the-program-sets-itself). Art-Net with
`"accurate"` now takes booleans too.

## Art-Net and sACN

```python
from led_protocols import ArtNetSender, E131Sender

# 0.12: ArtNetSender(destination="192.0.2.10", port=6454, universe=0, packet_size=510,
#           even_packet_size=True, dmx_start_address=1, pixel_count=100, pixels_per_device=0,
#           pre_amble=b"", post_amble=b"", rgb_order="GRB", white_mode="None", broadcast=False)
light = ArtNetSender("192.0.2.10", 100, color_order="GRB")
light.send(bytes(300))
light.close(blackout=True)

# 0.12: E131Sender.unicast(ChannelLayout(300), "192.0.2.10", source_name="example")
other = E131Sender("192.0.2.10", 100, source_name="example")
other.send(bytes(300))
other.close(blackout=True)
```

**`close()` no longer turns the lights dark**: that takes `close(blackout=True)`. sACN still ends its
streams.

| 0.12 | 0.13 |
| --- | --- |
| `ArtNetSender(destination=..., pixel_count=..., ...)` | `ArtNetSender(host, pixel_count)`, and every other setting has a default |
| `SharedArtNetSender(destination=...)` | `SharedArtNetSender(host)` |
| `E131Sender.unicast(ChannelLayout(300), destination, source_name=...)` | `E131Sender(host, 100)`, with the settings of the layout as keywords |
| `E131Sender.broadcast(layout, destination, ...)` | `E131Sender(host, 100, broadcast=True)` |
| `E131Sender.multicast(layout, ...)` | `E131Sender.multicast(100)` |
| `SharedE131Sender(E131Destinations.unicast(host, port), ...)` | `SharedE131Sender(host, port=port)` |
| `SharedE131Sender(E131Destinations.multicast(), ...)` | `SharedE131Sender.multicast()` |
| `clock=`, `service(now)` | none: the sender has a clock of its own |
| `close(False)` | `close()` |
| `close()` | `close(blackout=True)` |
| `channel_count` | `pixel_count`, LEDs, and `layout` |
| a service for Art-Net of your own | `service()`, once a second |
| `send` gave nothing | it gives `True`, and with sACN [sometimes `False`](protocols/e131.md#how-often) |

In 0.12 `service()` of sACN repeated the last frame that went out. Now it sends the newest, also if
that one failed.

sACN follows ANSI E1.31-2025 in two more points:

- [The same picture goes out three times](protocols/e131.md#how-often), and then about once a second.
  `send` gives `False` for a frame that it left out. In 0.12 every frame went out.
- The announcement of the universes names the `sync_universe` too.

## LIFX, Nanoleaf and Twinkly

```python
from led_protocols import LifxSender, NanoleafSender, TwinklySender

# 0.12: NanoleafSender(destination="192.0.2.10", port=60222, version=2, panel_ids=(101, 102))
panels = NanoleafSender("192.0.2.10", (101, 102))

# 0.12: TwinklySender(destination="192.0.2.10", version=3, token=token, pixel_count=250,
#                     source_pixels=tuple(range(250)), channel_order=(3, 0, 1, 2))
string = TwinklySender("192.0.2.10", 250, token=bytes(8), led_profile="RGBW")

# 0.12: LifxSender(destination="192.0.2.10", serial=serial, source=1234, tile_size=None,
#                  pixel_count=82, source_pixels=tuple(range(82)))
strip = LifxSender("192.0.2.10", 82, serial=bytes(6))

for light, channels in ((panels, 3), (string, 4), (strip, 3)):
    light.send(bytes(light.pixel_count * channels))
    light.close()
```

| 0.12 | 0.13 |
| --- | --- |
| `destination=` | `host`, the first argument |
| `NanoleafSender(panel_ids=...)` | the second argument |
| `pixel_count=` of `TwinklySender` and `LifxSender` | the second argument |
| `channel_order=(0, 1, 2)` | `led_profile="RGB"`, the default |
| `channel_order=(3, 0, 1, 2)` | `led_profile="RGBW"`. Other orders are gone: no light is known to have one. |
| `source_pixels=tuple(range(...))` | leave it out |
| `tile_size=None` | leave it out |
| `source=` a number chosen at random | leave it out |
| `send` of `NanoleafSender` and `TwinklySender` gave nothing | it gives `True` |

`service()` is new for LIFX and Twinkly. Call it once a second
[if your program has no new frame](senders.md#a-picture-that-stands-still).

LIFX gets hue and saturation rounded to the nearest number, where they were rounded down. The hue
grows by up to 2 of 65536 and the saturation by up to 1 of 65535. Brightness stays.

New defaults: Nanoleaf's `port` 60222 and `version` 2, Twinkly's `version` 3. They are
[not right for older Light Panels](protocols/nanoleaf.md) and
[for older Twinklys](protocols/twinkly.md#versions).

## Hue

```python
from led_protocols import HueSender

# 0.12: HueSender(destination="192.0.2.10", channel_ids=(7, 12), connect_timeout=5.0, ...)
area = HueSender(
    "192.0.2.10",
    (7, 12),
    psk_identity=b"hue-application-id",  # as before
    client_key=bytes.fromhex("00112233445566778899aabbccddeeff"),
    entertainment_id="12345678-1234-1234-1234-123456789abc",
)
area.connect(timeout=5.0)
area.send(bytes([255, 0, 0, 0, 128, 255]))
area.close()
```

| 0.12 | 0.13 |
| --- | --- |
| `destination=` | `host`, the first argument |
| `channel_ids=` | also the second argument |
| `connect_timeout=5.0` | `connect(timeout=5.0)` |
| after an error the sender was of no use | call `connect()` again |
| `send` before `connect()` raised `ConnectionError` | `RuntimeError` |
| any call but `close` after `close()` raised `ConnectionError` | `RuntimeError`, and `service()` does nothing |
| `service()` only read | it also sends the last frame again, 25 times a second |
| an area of more than 20 channels went out in one message | several messages of at most 20, as the bridge asks |
| every `ConnectionError` of the bridge had the same text | the text says why, if the bridge did |
| `close()` raised `TimeoutError` if it took too long | it gives up without an error |
| `send` gave nothing | it gives `True` |
| errors had no `errno` | they have the system's |

## Encoders

All settings of the `encode_` functions are named now, and have the defaults of the senders. A call
in the old way raises `TypeError`.

```python
from led_protocols.encoders import encode_adalight, encode_govee, encode_hue

frame = bytes([255, 0, 0])

# 0.12: encode_adalight(frame, "GRB")
encode_adalight(frame, color_order="GRB")

# 0.12: encode_govee(frame, False)
encode_govee(frame, stretch=False)

# 0.12: encode_hue(frame, "12345678-1234-1234-1234-123456789abc", (7,), 0)
encode_hue(frame, (7,), entertainment_id="12345678-1234-1234-1234-123456789abc")
```

| 0.12 | 0.13 |
| --- | --- |
| `encode_adalight(frame, "RGB")` | `encode_adalight(frame)`, or `color_order=` |
| `encode_govee(frame, stretch)` | `encode_govee(frame)`, or `stretch=False`. The default is `True`. |
| `encode_hue(frame, entertainment_id, channel_ids, sequence)` | `encode_hue(frame, channel_ids, entertainment_id=...)`. `sequence` is 0 by default. More than 20 channels raise `ValueError`. |
| `encode_nanoleaf_anim_data(frame, version, panel_ids)` | `encode_nanoleaf_anim_data(frame, panel_ids)`, or `version=1`. The default is 2. |

`RGBGather` can also put the colors of each LED in another order, with `color_order`.

## License

From 0.13 on the library is under [MIT](../LICENSE-MIT) or [Apache-2.0](../LICENSE-APACHE), as you
like. Versions up to 0.12.0 are under GPL-3.0.
