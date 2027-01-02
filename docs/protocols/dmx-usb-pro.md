# DMX USB Pro

`DmxUsbProEncoder` makes the bytes for a box that drives DMX lights, such as PAR lights and
LED bars, from a serial port. Your program opens the port and writes them.

It was tested against a simulated box and lights, made from Enttec's
[DMX USB Pro API 1.44](https://cdn.enttec.com/pdf/assets/70304/70304_DMX_USB_PRO_API.pdf) and
DMXking's manuals, and not yet on a real one. If you have such a box, please tell us
[in an issue](https://github.com/LedFx/led-protocols/issues) which one and whether it works.

```python
from led_protocols import DmxUsbProEncoder
from led_protocols.dmx_usb_pro import DmxUsbProLayout

encoder = DmxUsbProEncoder()
# A bar of 8 LEDs from channel 1, and a PAR from channel 30 whose first channel dims.
bar = encoder.add(DmxUsbProLayout(pixel_count=8))
par = encoder.add(
    DmxUsbProLayout(
        pixel_count=1,
        start_channel=30,
        pre_amble=b"\xff",
        white_mode="accurate",
    )
)
bar.fill(bytes([255, 0, 0] * 8))
par.fill(bytes([255, 200, 100]))

picture = encoder.encode()  # write these to the serial port, for each picture
assert len(picture) == 518
dark = encoder.blackout()  # and these at the end
```

## Which boxes

| Box | |
| --- | --- |
| Enttec DMX USB Pro | The protocol is theirs. |
| Enttec DMX USB Pro Mk2 | Its first port only. |
| DMXking ultraDMX Micro, RDM Pro, MAX | One universe. QLC+ sends them the same messages. |
| DMXking ultraDMX Pro, ultraDMX2 PRO | One universe, or two with `ports=2`. |
| Eurolite USB-DMX512-PRO | QLC+ sends it the same messages. |

The second port of a Mk2 is left out: a program needs a key from Enttec for it.

**An Enttec Open DMX USB is something else**, and so are the many cheap cables like it. They
have no processor: the computer itself has to make the DMX signal, again and again, with
the right times. This protocol does nothing there.

## The light's channels

| `DmxUsbProLayout` | Default | |
| --- | --- | --- |
| `pixel_count` | | LEDs in a frame. |
| `port` | 1 | Which universe of the box, 1 or 2. 2 needs `DmxUsbProEncoder(ports=2)`. |
| `start_channel` | 1 | The light's first channel, 1 to 512, as set on the light. |
| `pixels_per_device`, `pre_amble`, `post_amble` | none | [Groups](../colors.md#groups), for a dimmer or a strobe channel. |
| `color_order`, `white_mode` | `"RGB"`, `None` | [Color order and white](../colors.md). |

A light has to fit in the 512 channels of its port. That is at most 170 LEDs of three
channels, or 128 with white.

Lights share the box as they share [universes](../shared_universes.md): `fill` puts a frame
into the next picture, and `encode` gives that picture. A light without a new frame shows
its last one, and `add` raises `ChannelsTaken` if another light has some of the channels.
After `remove`, the next `encode` has the light's channels dark.

Levels outside 0 to 255 [are clamped](../frames.md#what-becomes-of-a-level). White comes out of the
bytes.

## The serial port

Open it with 8 data bits, no parity and no flow control. Enttec says that the baud rate does
nothing in its box, and the same USB chip is in several of DMXking's. For a box where it
counts, 250,000 is what QLC+ uses. A picture of one universe is 518 bytes, which take 21 ms
at that rate, and 45 ms at 115,200.

## Pace, and the end

The box repeats the last picture by itself, 1 to 40 times a second as set in it. So you may
send a picture only when it changes. More pictures than the box repeats are not shown.

It also repeats it when your program is gone, and the lights stay on. Write `blackout()`
and let the port send it before you close it. `blackout` has every channel at 0, also those
around the LEDs, for each port that has lights. The next `encode` has the last picture again.

With `ports=1` the picture goes to all outputs of a box. With `ports=2`, each port that
shows something has a message of its own.

## What box it is, and its rate

```python
from led_protocols.dmx_usb_pro import (
    DmxUsbProReader,
    DmxUsbProSerialNumber,
    ask_serial_number,
)

question = ask_serial_number()  # write these to the serial port
answer = bytes.fromhex("7e 0a 04 00 67 45 23 01 e7")  # and read what comes back
reader = DmxUsbProReader()
assert reader.feed(answer) == [DmxUsbProSerialNumber("01234567")]
```

| Question | Answer | |
| --- | --- | --- |
| `ask_manufacturer()` | `DmxUsbProManufacturer` | DMXking and others. Enttec's box says nothing. |
| `ask_device()` | `DmxUsbProDevice` | The same. The ultraDMX Pro is device 2 of DMXking. |
| `ask_serial_number()` | `DmxUsbProSerialNumber` | Every box has to answer, so it tells whether one is there. |
| `ask_parameters()` | `DmxUsbProParameters` | The firmware, and the times and the rate of the output. |

`feed` takes what the port gives, in any pieces, and returns the answers that are complete.
There is no answer to a question that a box doesn't know. OLA waits 200 ms, then asks the
next one.

**Ask before the first picture.** Any question but `ask_parameters()` ends the output of the
box until the next picture.

`set_parameters(break_time=..., mark_after_break=..., rate=...)` changes the rate, 1 to 40, or
0 for as often as the box can. It needs the two times as well: ask for the parameters, and
give back those that the box has. The box keeps the settings without power, so send this
only to change them. It gives no answer, and ends the output like a question.

## Sources

The firmware of these boxes is not public.

- Enttec's [DMX USB Pro API 1.44](https://cdn.enttec.com/pdf/assets/70304/70304_DMX_USB_PRO_API.pdf):
  the messages, the output and its rate, and the baud rate.
- DMXking's [manual of the ultraDMX Pro](https://dmxking.com/downloads/ultraDMX%20Pro%20User%20Manual%20%28EN%29.pdf),
  0080-700-1.1: the messages for two ports.
- The Open Lighting Project's [USB Protocol Extensions](https://wiki.openlighting.org/index.php/USB_Protocol_Extensions):
  the questions for the maker and the device.
- [OLA](https://github.com/OpenLightingProject/ola/tree/3f870a79b69e08a8553df360c82635113c192504/plugins/usbpro) and
  [QLC+](https://github.com/mcallegari/qlcplus/tree/20e54a5145d404cf7f98718255ba75ab2b681367/plugins/dmxusb/src),
  which are not by the makers: the wait of 200 ms, 250,000 baud, and which other boxes take the same
  messages. The tests have a [simulated box](../../tests/reference/dmx_usb_pro/SOURCE.md), checked
  with both.
