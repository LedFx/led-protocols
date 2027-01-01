# Several lights in the same universes

Two senders can't share a universe. Each packet has all channels of its universe, so each
sender would turn the other's lights dark. `SharedArtNetSender` and `SharedE131Sender` are
one sender for several lights, each with channels of its own:

```python
from led_protocols import SharedArtNetSender
from led_protocols.artnet import ArtNetLayout

sender = SharedArtNetSender(destination="192.0.2.10", sync=True)
spots = sender.add(ArtNetLayout(pixel_count=8, packet_size=512, white_mode="Accurate"))
strip = sender.add(ArtNetLayout(pixel_count=300, packet_size=512, dmx_start_address=33))

spots.fill(bytes(24))
strip.fill(bytes(900))
sender.send()  # one picture, with one packet for each universe

strip.remove()
sender.close()
```

For [E1.31 (sACN)](protocols/e131.md) the destinations are an object, and `add` also takes
a `priority`:

```python
from led_protocols import SharedE131Sender
from led_protocols.e131 import ChannelLayout, E131Destinations

sender = SharedE131Sender(E131Destinations.multicast(), source_name="example")
spots = sender.add(ChannelLayout(24), priority=120)
spots.fill(bytes(24))
sender.send()
sender.close()
```

- `fill` puts a frame into the next picture, and `send` sends that picture. A light without
  a new frame shows its last one, and one that never had a frame shows nothing.
- A light writes only into its own channels. `add` raises `ChannelsTaken` if another light
  has some of them. The error has the `universe`, the other light's channels there (`first`
  to `last`, counted from 1) and its `layout`.
- Lights in the same universe can have another size for it: each goes on in the next
  universe at its own. An Art-Net packet is as long as the longest of them needs, and even
  if one light has `even_packet_size`. It stays that long until the last light in the
  universe goes.
- In sACN they need the same priority. Otherwise `add` raises `UniverseSettingsDiffer`.
- `remove` turns only that light dark, at once. The others show their last picture once
  more. In sACN, a universe without another light ends its stream. If this can't go out, it
  is logged, and the next `send` does it.
- Lights come and go while the sender stays: sequence numbers go on, and so does the sACN
  CID.

Lights share the ports of a [DMX USB Pro](protocols/dmx-usb-pro.md) in the same way.

`led_protocols.sharing` can tell the same without a sender. `check_can_share(layout, other)`
raises `ChannelsTaken`, and `channels_in(layout, universe)` gives the channels that a light
has in a universe.
