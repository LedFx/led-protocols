# AWA (HyperSerial)

AWA drives an LED strip over USB at 2 Mbaud. It is Adalight with check bytes, so a
frame that the cable broke is left out instead of flashing. The board runs HyperSerial
for the [ESP32](https://github.com/awawa-dev/HyperSerialESP32),
the [ESP8266](https://github.com/awawa-dev/HyperSerialEsp8266) or
the [Raspberry Pi Pico](https://github.com/awawa-dev/HyperSerialPico). This firmware
doesn't take plain Adalight.

> **Not yet tested on a real board.** It was tested against a simulated light, made from the
> firmware of the three boards linked above. If you have one, please
> [tell us](https://github.com/LedFx/led-protocols/issues) which board and strip it is, and
> whether it works.

```python
from led_protocols.encoders import encode_awa

frame = bytes([255, 0, 0, 0, 128, 255])  # two LEDs
packet = encode_awa(frame)
assert packet[:3] == b"Awa"
```

`encode_awa(frame, color_order="RGB", white_mode=None, calibration=None)` returns the frame as
`bytes`. Your program opens the port and writes them. [HyperHDR opens it like this](#opening-the-port).

- A frame has 1 to 4,096 LEDs, and more raise `ValueError`. All three boards drop a longer
  frame without a word, so their LEDs would just stay as they are.
- Levels outside 0 to 255 [are clamped](../frames.md#what-becomes-of-a-level).
- Write each frame to its end. After half a frame, the board takes the next one for the
  rest of it, and both are lost.

## Which color order

Begin with `"RGB"`, the default. The firmware already turns the colors to the usual order of the
strip it is for. If the colors are wrong, the LEDs of your strip take them in another
order. Look up that order on the left, and your firmware at the top:

| Order of the LEDs | SK6812 or WS281x | APA102 | WS2801, ESP32 or ESP8266 | WS2801, Pico |
| --- | --- | --- | --- | --- |
| RGB | `GRB` | `BGR` | `RBG` | `RGB` |
| RBG | `BRG` | `GBR` | `RGB` | `RBG` |
| GRB | `RGB` | `BRG` | `GBR` | `GRB` |
| GBR | `BGR` | `RBG` | `GRB` | `GBR` |
| BRG | `RBG` | `GRB` | `BGR` | `BRG` |
| BGR | `GBR` | `RGB` | `BRG` | `BGR` |

So a WS2801 strip that moves from an ESP32 to a Pico needs another order.
(The firmware's own orders: [ESP32](https://github.com/awawa-dev/HyperSerialESP32/blob/4e851a8e07e0c3639ade12d8c2b0ad3020e1fe47/src/main.cpp#L62-L80), [ESP8266](https://github.com/awawa-dev/HyperSerialEsp8266/blob/9a3cec79856a396f1900a941349f249a00db238f/src/main.cpp#L61-L69), [Pico](https://github.com/awawa-dev/HyperSerialPico/blob/d71669a58c77cd2efa21fe110ff9491667e7d28c/include/leds.h#L80-L172).)

## White LEDs (SK6812)

Either the board makes the white, or you send it.

**The board makes it** when you send red, green and blue only. A calibration changes its
white:

```python
from led_protocols.encoders import AwaCalibration, encode_awa

frame = bytes([255, 255, 255, 0, 128, 255])  # two LEDs
neutral = AwaCalibration(gain=255, red=176, green=176, blue=112)
packet = encode_awa(frame, calibration=neutral)
assert packet[:3] == b"AwA"
```

`gain` is the strength of the white LEDs, and the others are how much of each color a white
one replaces. The board uses them from the next frame on, until it restarts. So send them
with every frame, as HyperHDR does. The firmware starts with 255, 160, 160, 160 for cold
white and 255, 176, 176, 112 for neutral white. On the Pico the neutral one starts with the
numbers for cold white too: send the calibration above.

**You send it** with [`white_mode`](../colors.md) `"zero"`, `"brighter"` or `"accurate"`, or with
`"given"` and a fourth value for each LED in the frame. This needs firmware 11 (March 2026) or
later: an older one drops the frame. The board doesn't calibrate then, so you can't give both.

Firmware for WS281x and WS2801 refuses a frame with a white mode. Firmware for APA102 takes
the fourth level as the brightness, so with `"zero"` its strip stays dark. Leave
`white_mode` out for all of these.

## The bytes

| Bytes | |
| --- | --- |
| `A` `w` `a` | Three levels for each LED |
| or `A` `w` `A` | The same, and a calibration after the last LED |
| or `A` `W` `a` | Four levels for each LED, white last |
| 2 | The LED count less 1, high byte first |
| 1 | The two bytes of the count XOR `0x55` |
| 3 or 4 for each LED | The levels |
| 4, only after `AwA` | The calibration: gain, red, green, blue |
| 3 | The check bytes |

The check bytes are over the levels and the calibration. Each is a sum modulo 255:

1. of the bytes;
2. of the first sum, as it was after each byte;
3. of each byte XOR its place, counted from 0 and modulo 256. If it is `0x41`, an `A`, then
   `0xaa` is sent. Otherwise a board that gave up the frame could take it for the start of
   the next one.

The ESP8266 checks only the first two. Modulo 255 a level of 0 is the same as 255, so it
shows a frame in which one became the other. The ESP32 and the Pico miss that only in
places 0 and 255 of every 256 bytes.

In the code: HyperHDR's [header](https://github.com/awawa-dev/HyperHDR/blob/56912d746cebd3c7fa78186991574758554cce7c/sources/led-drivers/serial/DriverSerialAdalight.cpp#L87-L125),
[frame](https://github.com/awawa-dev/HyperHDR/blob/56912d746cebd3c7fa78186991574758554cce7c/sources/led-drivers/serial/DriverSerialAdalight.cpp#L170-L228) and
[four channels](https://github.com/awawa-dev/HyperHDR/blob/56912d746cebd3c7fa78186991574758554cce7c/sources/led-drivers/serial/DriverSerialAdalight.cpp#L127-L168), and the
firmware's [reader](https://github.com/awawa-dev/HyperSerialESP32/blob/4e851a8e07e0c3639ade12d8c2b0ad3020e1fe47/include/main.h#L83-L336).

## How fast

At 2 Mbaud, 300 LEDs with three levels take 4.5 ms. The strip is slower: a WS281x LED takes
30 µs and an SK6812 one 40 µs, so 300 of them can show 111 or 83 frames a second. If frames
come faster, the board leaves some out.

The firmware is built for one speed, normally 2,000,000 baud. Not every USB chip can do it:

| Chip or board | Most baud, by the makers of the firmware |
| --- | --- |
| CP2102 | 1,000,000, with firmware built for it |
| CH340G | 2,000,000 |
| CH9102, CP2104 | 4,000,000, with firmware built for it |
| Pico, ESP32-S2 | They have USB themselves, so any number will do |

## Opening the port

This is what HyperHDR does, for whoever writes the part that owns the port. It does it only
with its setting "handshake" on. The port has 8 data bits, no parity, 1 stop bit and no flow
control.

**1. Find the board** ([source](https://github.com/awawa-dev/HyperHDR/blob/56912d746cebd3c7fa78186991574758554cce7c/sources/led-drivers/serial/ProviderSerial.cpp#L326-L361)).
HyperHDR looks for the first two rows first, then for the others.

| USB vendor and product | Board |
| --- | --- |
| `2e8a:000a`, `2e8a:0009` | Pico (RP2040, RP2350) |
| `303a:80c2` | ESP32-S2 (Lolin S2 mini) |
| `303a` with any other | ESP32 with its own USB |
| `10c4:ea60` | CP210x |
| `1a86:7523`, `1a86:55d4` | CH340, CH9102 |

**2. Open it, then wake the board** ([source](https://github.com/awawa-dev/HyperHDR/blob/56912d746cebd3c7fa78186991574758554cce7c/include/led-drivers/serial/EspTools.h#L41-L104)).
The hello is these 14 bytes, a header with a check that no frame can have and the letters
`hyperhdr`:

```text
41 77 41 2a a2 15 68 79 70 65 72 68 64 72
```

| Board | Steps |
| --- | --- |
| Pico | DTR on, RTS on, wait 10 ms, send the hello. No reset. |
| ESP32-S2 | Send the hello, DTR on, RTS on, RTS off. No reset. |
| `1106:3483`, which a Raspberry Pi 4 may report by mistake | As the ESP32-S2 |
| Any board, if the user says so ("force detection") | As the ESP32-S2 |
| All others | DTR on, RTS off, wait 50 ms. DTR off, RTS on, wait 150 ms: this resets the board. RTS off, wait 100 ms. No hello: the board says its own when it starts. |

Keep DTR on for the Pico, which reads only while it is.

**3. Wait for the answer** ([source](https://github.com/awawa-dev/HyperHDR/blob/56912d746cebd3c7fa78186991574758554cce7c/include/led-drivers/serial/EspTools.h#L106-L136)), for up to
one second. It has `Awa driver 11.` in it, where 11 is the version of the firmware. The
ESP32 and the Pico send a line of statistics before it. Without an answer HyperHDR
writes an error to its log and sends frames all the same.

**4. When closing** ([source](https://github.com/awawa-dev/HyperHDR/blob/56912d746cebd3c7fa78186991574758554cce7c/sources/led-drivers/serial/ProviderSerial.cpp#L136-L170)),
send the hello with `35` in place of `15`. The board answers with its statistics: how many
frames it got and showed in the last second. HyperHDR waits up to 600 ms for them.

If a write takes longer than a second, HyperHDR counts it, and after more than five it closes
the port ([source](https://github.com/awawa-dev/HyperHDR/blob/56912d746cebd3c7fa78186991574758554cce7c/sources/led-drivers/serial/ProviderSerial.cpp#L269-L324)).

## Sources

Everything here is from the code of its makers:

- HyperHDR, at [56912d7](https://github.com/awawa-dev/HyperHDR/tree/56912d746cebd3c7fa78186991574758554cce7c):
  the packet, and how to open the port.
- HyperSerial for the [ESP32](https://github.com/awawa-dev/HyperSerialESP32/tree/4e851a8e07e0c3639ade12d8c2b0ad3020e1fe47),
  the [ESP8266](https://github.com/awawa-dev/HyperSerialEsp8266/tree/9a3cec79856a396f1900a941349f249a00db238f) and the
  [Pico](https://github.com/awawa-dev/HyperSerialPico/tree/d71669a58c77cd2efa21fe110ff9491667e7d28c): what a
  board takes, white, its speed, and the order of the colors. The tests run
  [the firmware](../../tests/reference/hyperserial/SOURCE.md).
