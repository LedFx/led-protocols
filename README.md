# led-protocols

Sends LED frames from Python to lights on the network: to WLED, sACN and Art-Net
controllers, Hue, LIFX, Nanoleaf, Twinkly, WiZ and Yeelight, and as OSC or Open Pixel Control.
It also makes the bytes for Adalight, AWA, DMX USB Pro, Govee and OpenRGB. You give it the red,
green and blue of every LED, and it makes the packets and sends them.

The work is done in Rust, and a send that takes long doesn't hold up your other Python
threads. NumPy is the only dependency.
[BENCHMARKS.md](https://github.com/LedFx/led-protocols/blob/main/BENCHMARKS.md) compares it with
other libraries. The library comes from [LedFx](https://github.com/LedFx/LedFx) and doesn't need it.

## Install

```sh
python -m pip install led-protocols
```

There are wheels for the platforms listed below. Elsewhere pip builds the library, which needs
[Rust](https://rustup.rs). To get an error there instead, add `--only-binary=led-protocols`.

## Example

This turns 100 LEDs on a WLED red. Put the address of your light in place of `192.0.2.10`.

```python
import numpy as np

from led_protocols import DDPSender

frame = np.zeros((100, 3), dtype=np.uint8)  # 100 LEDs, each with red, green and blue
frame[:, 0] = 255

with DDPSender("192.0.2.10", 100) as light:
    light.send(frame)
```

WLED goes back to its own effect a few seconds after the last frame. So a program sends frames all
the time, or [keeps the last one alive](https://github.com/LedFx/led-protocols/blob/main/docs/senders.md#a-picture-that-stands-still).

## Protocols

The senders own their socket and send. Import them from `led_protocols`. The `encode_`
functions and `RGBGather` are in `led_protocols.encoders`: they return the bytes, and your
program sends them. So does `DmxUsbProEncoder`, which is in `led_protocols`.

| Protocol | In Python | Lights | Most LEDs in one sender |
| --- | --- | --- | --- |
| [Adalight](https://github.com/LedFx/led-protocols/blob/main/docs/protocols/adalight.md) | `encode_adalight` | Arduino and others on a serial port | 65,536 |
| [Art-Net](https://github.com/LedFx/led-protocols/blob/main/docs/protocols/artnet.md) | `ArtNetSender`, `SharedArtNetSender` | WLED, Art-Net nodes, stage lights | 5,592,405 |
| [AWA](https://github.com/LedFx/led-protocols/blob/main/docs/protocols/awa.md) | `encode_awa` | HyperSerial on an ESP32, ESP8266 or Pico. Not tried on a real one yet. | 4,096 |
| [DDP](https://github.com/LedFx/led-protocols/blob/main/docs/protocols/ddp.md) | `DDPSender` | WLED and other LED controllers | 1,431,655,765 |
| [DMX USB Pro](https://github.com/LedFx/led-protocols/blob/main/docs/protocols/dmx-usb-pro.md) | `DmxUsbProEncoder` | DMX lights, through a box on a serial port. Not tried on a real one yet. | 170 on a port |
| [E1.31 (sACN)](https://github.com/LedFx/led-protocols/blob/main/docs/protocols/e131.md) | `E131Sender`, `SharedE131Sender` | WLED, sACN nodes, stage lights | 10,922,496 |
| [Govee](https://github.com/LedFx/led-protocols/blob/main/docs/protocols/govee.md) | `encode_govee` | Govee lights with local control | 255 segments |
| [Hue Entertainment](https://github.com/LedFx/led-protocols/blob/main/docs/protocols/hue.md) | `HueSender`, `encode_hue` | Philips Hue, through the bridge | 256 channels |
| [LIFX](https://github.com/LedFx/led-protocols/blob/main/docs/protocols/lifx.md) | `LifxSender` | LIFX strips and tiles, no single bulbs | 65,535 on a strip, 255 tiles |
| [Nanoleaf](https://github.com/LedFx/led-protocols/blob/main/docs/protocols/nanoleaf.md) | `NanoleafSender`, `encode_nanoleaf_anim_data` | Nanoleaf panels | 8,188 panels, 255 with version 1 |
| [Open Pixel Control](https://github.com/LedFx/led-protocols/blob/main/docs/protocols/opc.md) | `OPCSender` | OPC servers that listen on UDP. Most take only TCP. | 21,834 |
| [OpenRGB](https://github.com/LedFx/led-protocols/blob/main/docs/protocols/openrgb.md) | `encode_openrgb` | What an OpenRGB server controls | 65,535 |
| [OSC](https://github.com/LedFx/led-protocols/blob/main/docs/protocols/osc.md) | `OSCSender` | Programs that take OSC | 1,000,000 |
| [Twinkly](https://github.com/LedFx/led-protocols/blob/main/docs/protocols/twinkly.md) | `TwinklySender` | Twinkly | 76,800 RGB, 57,600 RGBW |
| [UDP realtime](https://github.com/LedFx/led-protocols/blob/main/docs/protocols/udp_realtime.md) | `UDPRealtimeSender` | WLED, HyperHDR | 65,536 |
| [WiZ](https://github.com/LedFx/led-protocols/blob/main/docs/protocols/wiz.md) | `WizSender` | WiZ lamps and strips with color. Not tried on a real one yet. | 1 color, or 12 runs of segments |
| [Yeelight](https://github.com/LedFx/led-protocols/blob/main/docs/protocols/yeelight.md) | `YeelightSender`, `encode_yeelight` | Yeelight lamps and back lights, no Cubes. Not tried on a real one yet: [tell us](https://github.com/LedFx/led-protocols/issues) how it goes. | 1 color |
| [The SDK of a maker](https://github.com/LedFx/led-protocols/blob/main/docs/protocols/rgb_gather.md) | `RGBGather` | Lights with a library of their own | 1,000,000 |

The numbers are what the sender takes. Most lights take far fewer.

[How every sender works](https://github.com/LedFx/led-protocols/blob/main/docs/senders.md) is the page to begin with.

[Color order, white LEDs and groups](https://github.com/LedFx/led-protocols/blob/main/docs/colors.md),
[several lights in the same universes](https://github.com/LedFx/led-protocols/blob/main/docs/shared_universes.md) and
[how packets go out](https://github.com/LedFx/led-protocols/blob/main/docs/sending.md) have pages of their own.

## Frames and levels

A frame (`led_protocols.Frame`) is one of

- `bytes`, `bytearray` or a `memoryview` of contiguous unsigned bytes: red, green and blue of
  the first LED, then of the next.
- a NumPy array of shape `(LEDs, 3)`, of integers, floats or booleans.

Levels go from 0 to 255 in every protocol. What is below becomes 0, what is above becomes 255,
and floats are cut off, not rounded. NaN raises `ValueError`. OSC sends the level divided by 255.
[The page on frames](https://github.com/LedFx/led-protocols/blob/main/docs/frames.md) has the details.

`send` copies the frame first. Don't change it in another thread until `send` is back.

## Errors

- `ValueError` and `TypeError`: the sender doesn't take the frame or a setting, and nothing was
  sent.
- `OSError`: the system could not send, or not in time. It is a `ConnectionRefusedError` if
  nothing listens on the light's port, and has the `errno` `EHOSTUNREACH` or `ENETUNREACH` if
  there is no way to the light.
- `RuntimeError`: the sender is closed, or it is for Hue or Yeelight, which have a session, and
  `connect()` was not called yet.

A `send` that succeeds doesn't prove that the light is there, because UDP has no answer. The
error often comes with a later `send`. Multicast and broadcast never report a light that is
gone. Hue and Yeelight do answer: their `connect()` raises `TimeoutError` if none came in time.
[More about errors](https://github.com/LedFx/led-protocols/blob/main/docs/errors.md).

An address is a `str` or an `ipaddress.IPv4Address`. Strings can be host names, which are
looked up when the sender is made. Only `HueSender` sends over IPv6, and it takes no host
names. The others raise `ValueError` for an `IPv6Address`. So do all for an empty address and for
`0.0.0.0`, which would be your own computer.

## Threads and the GIL

Threads can share a sender. Its calls wait for each other, so frames never mix. With `HueSender`,
`send` can raise `TimeoutError` if several threads send without a pause.

`send` blocks until the system has taken the whole frame, for 200 ms at most, and before
that waits for a call of another thread. Other Python threads run while it waits, and while
it converts and sends a large frame. A small one, of up to 4,096 LEDs in 8 packets on Linux
and 4 elsewhere, goes out with the GIL. That takes less than 50 us on a desktop computer, and
to get the GIL back from a thread that computes in Python takes 5 ms. In an `asyncio` program
call it in a worker thread if 200 ms are too long for your event loop, and
`connect()` of Hue and Yeelight always.

The library starts no threads. If your program has no new frame, it has to call `service()` from
time to time, but not for Nanoleaf and Open Pixel Control. For E1.31 call it while frames go out too.
On free-threaded Python the GIL stays off.

`close()` can be called twice.

## Platforms

CPython 3.11 to 3.15, and free-threaded 3.14t and 3.15t. Free-threaded 3.13t is not supported.

| System | Wheels |
| --- | --- |
| Linux | x86-64 and AArch64 with glibc 2.28 or newer, ARMv7 with glibc 2.31 or newer |
| Windows | x86-64 |
| macOS | Intel, ARM64 |

On a Raspberry Pi 2 or newer, the 32-bit Raspberry Pi OS uses the ARMv7 wheels and the 64-bit
one the AArch64 wheels. There are no wheels for musl (Alpine), Windows on ARM64, 32-bit x86
and ARMv6. On ARMv6 (Raspberry Pi Zero and 1) pip takes a wheel from
[piwheels](https://www.piwheels.org) if that has built one for the system's Python, and
otherwise builds the library, which needs Rust.

The package has type hints, and the [types](https://github.com/LedFx/led-protocols/blob/main/docs/senders.md#types) for your own.

## Moving to 0.13

[This page](https://github.com/LedFx/led-protocols/blob/main/docs/moving-to-0.13.md) has what changed since 0.12 and what to write instead.

## Moving from ledfx-senders

Up to version 0.11.0 this package was `ledfx-senders`, imported as `ledfx_senders`. Only the
name changed: install `led-protocols` and import `led_protocols`. The two can be installed side
by side. `ledfx-senders` stays on PyPI for what already uses it, and new versions are
`led-protocols` only.

## Working on the library

[CONTRIBUTING.md](https://github.com/LedFx/led-protocols/blob/main/CONTRIBUTING.md) has how to build and test it, and how releases are made.
[CHANGELOG.md](https://github.com/LedFx/led-protocols/blob/main/CHANGELOG.md) has what changed, and
[PROVENANCE.md](https://github.com/LedFx/led-protocols/blob/main/PROVENANCE.md) where the code comes from.

## License

[MIT](https://github.com/LedFx/led-protocols/blob/main/LICENSE-MIT) or
[Apache-2.0](https://github.com/LedFx/led-protocols/blob/main/LICENSE-APACHE), as you like. Versions
up to 0.12.0 are under GPL-3.0. The Rust crates in the wheels have
[licenses of their own](https://github.com/LedFx/led-protocols/blob/main/LICENSE-THIRD-PARTY.txt), and so
do [some of the tests](https://github.com/LedFx/led-protocols/blob/main/PROVENANCE.md#licenses).
