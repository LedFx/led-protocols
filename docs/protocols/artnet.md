# Art-Net

`ArtNetSender` sends ArtDmx packets over UDP, for WLED, Art-Net nodes and lighting
controllers.

```python
from led_protocols import ArtNetSender

with ArtNetSender("192.0.2.10", 100, universe=0) as light:
    light.send(bytes(300))  # red, green and blue for each of the 100 LEDs
```

It is used [like every sender](../senders.md). For several lights in the same universes there is
[`SharedArtNetSender`](../shared_universes.md).

| Argument | Default | |
| --- | --- | --- |
| `host` | | The receiver: a host name, an IPv4 address or an `IPv4Address`. |
| `pixel_count` | | LEDs in a frame. |
| `port` | 6454 | |
| `universe` | 0 | The first universe, 0 to 32767: all 15 bits of the port address. |
| `start_channel` | 1 | The light's first channel in the first universe, 1 to 512. |
| `universe_size` | 510 | Channels used in a universe, 1 to 512. 510 are 170 whole RGB LEDs. |
| `even_packet_size` | `True` | Whether to add a channel to packets of an odd length. |
| `pixels_per_device`, `pre_amble`, `post_amble` | none | [Groups](../colors.md#groups). |
| `color_order`, `white_mode` | `"RGB"`, `None` | [Color order and white](../colors.md). |
| `broadcast` | `False` | Whether `host` is a broadcast address. |
| `sync` | `False` | Whether an ArtSync follows every frame. |

Many programs count universes from 1. Art-Net begins with 0.

The whole light has to fit below universe 32768. That is 5,570,560 RGB LEDs with 510
channels in each universe, or 5,592,405 with 512.

## WLED

WLED first listens on the port for sACN, 5568, and not on the one for Art-Net. So `send` raises
[`ConnectionRefusedError`](../errors.md). In WLED's Sync settings, under "Network DMX input", choose the
type "Art-Net". The page then also changes "Start universe" from 1 to 0, which is where `ArtNetSender`
begins. Save, and restart WLED.

If the wrong LEDs light up, look at "Start universe". WLED drops the universes below it, and shows the
one with this number from the first LED on. It is still 1 if the port was set in another way, as a
"Custom port" or in WLED's configuration. Then change it to 0, or pass `universe=1`.

Art-Net was [shown on a real WLED](../senders.md#on-a-real-light).

## Packets

Universes are always `universe_size` channels apart. What is sent has at least two channels,
and with `even_packet_size` an even number of them. Added channels are 0 and never belong to
the next universe. Art-Net asks for an even length. `even_packet_size=False` with an odd
`universe_size` is there for receivers that want it, and is not strictly Art-Net.

`start_channel` moves the whole light, with what stands before and after its groups.

The packets of a universe are numbered from 1 to 255, then from 1 again: 0 would say that a
packet has no number. Each universe has numbers of its own, because a receiver looks for
late packets in one universe at a time. Packets that did not go out don't use up a number.

## ArtSync

A light with several universes may show each as it arrives, so that a picture tears. With
`sync=True` an ArtSync packet follows every frame, also the dark one of `close`, and the
receiver shows all of them at once. It goes where the universes go: to the one receiver, or
to the broadcast address with `broadcast`. The
[specification](https://art-net.org.uk/downloads/art-net.pdf) wants a broadcast, but that
would reach the lights of other senders on this computer too, in the middle of their frames.

Not every receiver knows ArtSync: WLED and OLA ignore it, as their code shows. One that does waits
for it from then on, until none has come for four seconds.

## Levels

White comes out of the levels as you give them, with the precision of their type. Only then
they become bytes, and what is outside 0 to 255
[is clamped](../frames.md#what-becomes-of-a-level). So red 300, green 200 and blue 100 with
`"accurate"` are red 200, green 100, blue 0 and white 100.

## Keeping the light awake

A node may let go of the lights if it hears nothing for a while, and a packet can get lost.
`service_interval` is 0.8 seconds: call `service()` that often, and
[the last picture goes out again](../senders.md#a-picture-that-stands-still), with its ArtSync. The
specification repeats a picture about every 4 seconds, and recommends 0.8 to 1 second. WLED goes back
to its own effect after 2.5 seconds, and with these 0.8 seconds one repeat may get lost.

## Closing

`close()` leaves the lights as they are. `close(blackout=True)` has 200 ms of its own to set
**every** channel of the sender's universes to 0 first, also those around the groups and the
padding. That picture goes out three times, as a packet can get lost, and a node shows the last
levels it got. If that fails, the error is logged.

## Sources

- Artistic Licence's [specification of Art-Net 4](https://art-net.org.uk/downloads/art-net.pdf),
  document revision 1.4dp of 23 October 2025: the packets, their numbers, even lengths, ArtSync and
  its four seconds, and how often to repeat a picture.
- [WLED](https://github.com/wled/WLED/blob/3104d5cc867b157d5836928af32085ca66786e32/wled00/e131.cpp) 16.1.0, [OLA](https://github.com/OpenLightingProject/ola/blob/3f870a79b69e08a8553df360c82635113c192504/plugins/artnet/ArtNetNode.cpp) and
  [rpidmx512](https://github.com/vanvught/rpidmx512/blob/f734c20cb2ef9ea3206a3124a0361b49606dd217/lib-artnet/src/node/artnetnode.cpp): what a receiver does with these
  packets. WLED's [first universe and port](https://github.com/wled/WLED/blob/3104d5cc867b157d5836928af32085ca66786e32/wled00/wled.h#L476-L477),
  [which universes it drops](https://github.com/wled/WLED/blob/3104d5cc867b157d5836928af32085ca66786e32/wled00/e131.cpp#L146), and
  [what its settings page does](https://github.com/wled/WLED/blob/3104d5cc867b157d5836928af32085ca66786e32/wled00/data/settings_sync.htm#L17) with
  "Art-Net". The tests have simulators of [WLED](../../tests/reference/wled/SOURCE.md) and of
  [an rpidmx512 node](../../tests/reference/dmx_node/SOURCE.md).
