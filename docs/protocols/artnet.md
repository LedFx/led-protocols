# Art-Net

`ArtNetSender` sends ArtDmx packets over UDP, for WLED, Art-Net nodes and lighting
controllers.

```python
from led_protocols import ArtNetSender

sender = ArtNetSender(
    destination="192.0.2.10",
    port=6454,
    universe=0,
    packet_size=510,
    even_packet_size=True,
    dmx_start_address=1,
    pixel_count=100,
    pixels_per_device=0,
    pre_amble=b"",
    post_amble=b"",
    rgb_order="RGB",
    white_mode="None",
    broadcast=False,
)
sender.send(bytes(300))  # red, green and blue for each of the 100 LEDs
sender.close()
```

All arguments are keywords, and only `sync` has a default. `SharedArtNetSender` with an
`ArtNetLayout` has defaults for most of them, also for one light: see
[several lights in the same universes](../shared_universes.md).

| Argument | |
| --- | --- |
| `destination` | The receiver: a host name, an IPv4 address or an `IPv4Address`. |
| `port` | Art-Net uses 6454. |
| `universe` | The first universe, 0 to 32767: all 15 bits of the port address. |
| `packet_size` | Channels used in a universe, 1 to 512. 510 are 170 whole RGB LEDs. |
| `even_packet_size` | Whether to add a channel to packets of an odd length. |
| `dmx_start_address` | The light's first channel in the first universe, 1 to 512. |
| `pixel_count` | LEDs in a frame. |
| `pixels_per_device`, `pre_amble`, `post_amble` | [Groups](../colors.md#groups). |
| `rgb_order`, `white_mode` | [Color order and white](../colors.md). |
| `broadcast` | Whether `destination` is a broadcast address. |
| `sync` | Whether an ArtSync follows every frame. Off by default. |

The whole light has to fit below universe 32768. That is 5,570,560 RGB LEDs with 510
channels in each universe, or 5,592,405 with 512. `ArtNetSender.validate_layout(...)` checks
a layout without making a sender.

## Packets

Universes are always `packet_size` channels apart. What is sent has at least two channels,
and with `even_packet_size` an even number of them. Added channels are 0 and never belong to
the next universe. Art-Net asks for an even length. `even_packet_size=False` with an odd
`packet_size` is there for receivers that want it, and is not strictly Art-Net.

`dmx_start_address` moves the whole light, with what stands before and after its groups.

The packets of a universe are numbered from 1 to 255, then from 1 again: 0 would say that a
packet has no number. Each universe has numbers of its own, because a receiver looks for
late packets in one universe at a time. Before version 0.10.0 they went from 0 to 255, with
one count for all universes. Packets that did not go out don't use up a number.

## ArtSync

A light with several universes may show each as it arrives, so that a picture tears. With
`sync=True` an ArtSync packet follows every frame and the dark frame of `close`, and the
receiver shows all of them at once. It goes where the universes go: to the one receiver, or
to the broadcast address with `broadcast`. The
[specification](https://art-net.org.uk/downloads/art-net.pdf) wants a broadcast, but that
would reach the lights of other senders on this computer too, in the middle of their frames.

Not every receiver knows ArtSync, and WLED ignores it. One that does waits for it from then
on, until none has come for four seconds.

## Levels

Levels outside 0 to 255 [wrap](../frames.md#what-becomes-of-a-level). White comes out of the
original levels, before they become bytes, with the precision of their type. `Accurate`
can't subtract booleans and raises `TypeError` for them. NaN and infinity raise
`ValueError`, also if the subtraction makes them.

## Time and closing

A frame has 200 ms to go out. After that `send` raises [`OSError`](../errors.md).

`close()` waits for a `send` in another thread, then has 200 ms of its own to set **every**
channel of the sender's universes to 0, also those around the groups and the padding. It
closes the socket even if that fails, and logs the error. So it can take longer than 200 ms
in all. `close(False)` leaves out the dark frame. A second `close` does nothing.
