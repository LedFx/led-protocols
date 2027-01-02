# Color order, white LEDs and groups

A frame is always red, green, blue. What the light wants instead is a setting of the
sender.

| Setting | DDP | Art-Net | E1.31 | DMX USB Pro | UDP realtime |
| --- | --- | --- | --- | --- | --- |
| `rgb_order`, with DDP and UDP realtime `color_order` | yes | yes | yes | yes | yes |
| `white_mode` | yes | yes | yes | yes | `DRGBW` only |
| groups, `pre_amble`, `post_amble` | no | yes | yes | yes | no |

The order is one of `RGB`, `RBG`, `GRB`, `GBR`, `BRG` and `BGR`. The encoders for Adalight and
AWA and `RGBGather` have a `color_order`, and [AWA](protocols/awa.md#white-leds-sk6812) has a
`white_mode` too.

`white_mode` says what the white LED of an RGBW light shows. White is the fourth channel of
an LED:

| `white_mode` | Channels for each LED | White | Red, green, blue |
| --- | --- | --- | --- |
| `None` | 3 | none | as they are |
| `Zero` | 4 | dark | as they are |
| `Brighter` | 4 | the least of the three | as they are |
| `Accurate` | 4 | the least of the three | less by the white |

`DDPSender`, `UDPRealtimeSender` and `encode_awa` have them in small letters, `"zero"`,
`"brighter"` and `"accurate"`, and `None` without quotes. They also have `"given"`: there a frame
has four values for each LED, red, green, blue and white, and all four go out as they are.

With DDP, E1.31, DMX USB Pro, UDP realtime and AWA the levels become bytes first, and the white
comes out of these bytes. [Art-Net](protocols/artnet.md#levels) takes the white out of the
original levels.

## Groups

For a light made of several devices in a row, Art-Net, E1.31 and DMX USB Pro can put fixed
channels around each of them:

- `pixels_per_device` is the number of LEDs in a group. 0 makes all LEDs one group.
- `pre_amble` and `post_amble` are `bytes` that stand before and after every group.

An incomplete last group is left out.
