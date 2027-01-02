# WiZ

WiZ lamps (sold as WiZ, and by Philips and others as "WiZ Connected") take commands on
the local network. `WizSender` streams colors to one of them.

**Not yet tested on a real lamp.** It was tested against a simulated one, made from
[pywizlight][pywizlight] and the reports of owners. If you have a WiZ lamp, please
[tell us](https://github.com/LedFx/led-protocols/issues) which one, its firmware, and
whether it works.

One color for the whole lamp:

```python
from led_protocols import WizSender

with WizSender("192.0.2.10") as lamp:
    lamp.send(bytes([255, 100, 0]))  # one pixel: the color of the whole lamp
```

A strip or lamp with segments shows up to 12 runs of color. `run_widths` has how many
segments each run covers, and a frame has one pixel for each run:

```python
from led_protocols import WizSender

segments = 18
runs = min(12, segments)
widths = tuple((i + 1) * segments // runs - i * segments // runs for i in range(runs))

with WizSender("192.0.2.11", run_widths=widths) as strip:
    strip.send(bytes(runs * 3))
```

It is used [like every sender](../senders.md), but takes no number of LEDs: that is 1, or the
number of runs.

| Argument | Default | |
| --- | --- | --- |
| `host` | | The lamp: a host name, an IPv4 address or an `IPv4Address`. |
| `port` | 38899 | |
| `run_widths` | `None` | A tuple of 1 to 12 widths, each 1 to 255, or `None` for one color. Segments after the last run stay dark. |
| `scene_id` | 258 | The custom mode that [runs](#before-the-first-frame) are sent as, 256 to 65535. |
| `min_dimming` | 10 | The least brightness the lamp takes, 1 to 100 percent. |
| `off_for_black` | `False` | Whether [black](#black) switches the lamp off. |
| `key` | `None` | The 16 bytes of the home's key, for [signed requests](#signed-requests). |
| `frames_per_second` | 20 | 1 to 30. |

Levels outside 0 to 255 [are clamped](../frames.md#what-becomes-of-a-level).

## Messages a second

Each frame is one message. WiZ names no limit. These are the reports we found:

- A strip (`ESP25_MHORGB_01`, firmware 1.38.0) took
  [30 and more a second][strip] and dropped none.
- Two lamps were driven for 15 minutes by a program that sends
  [at most 28 a second][film]. It had 4,286 new pictures in that time, so about 5 a second.
- A lamp (`ESP25_SHRGB_01`, firmware 1.38.0) that got one message a second
  [missed 6 of 40][sleep]: it sleeps between messages to save power.
- openHAB warns that too many commands too quickly can make a lamp
  [stop answering for a while][openhab]. It gives no number.

So the sender sends 20 a second unless you say otherwise, and never more than 30. If a lamp
falls behind or stops answering, set `frames_per_second` to 10.

`send` returns whether something went out. A frame that comes too soon is dropped. A frame
that shows the same as the last one goes out once a second, because messages get lost and
the sender doesn't wait for the lamp's answer. So keep calling `send`, also for a picture that
stands still, or call `service()` every second, which is `service_interval`. It sends the last frame
again after 0.8 seconds already, so that a call that comes a little early is not in vain, or, once the pace allows it, the newest one that came too soon.

WiZ publishes no description of this protocol: its [reference for
programs](https://docs.pro.wizconnected.com/) is for the cloud only. Everything here comes from people who
looked at their own lamps. What was seen on which lamp, and what is only reported, is in
[the simulated lamp's list](../../tests/reference/wiz/SOURCE.md).

## Black

A lamp can't simply be told black:

- It refuses a color with every channel at 0
  ([seen on `ESP25_SHRGB_01`, firmware 1.38.0][setpilot];
  [OpenRGB][openrgb] found the same).
- It has a least brightness, 10 percent on many lamps and 1 on some.
- It can be switched off. But firmware 1.39.1 was reported to
  [stop answering some minutes after an off][hang], on 12 of 12 lamps with an `ESP03` or
  `ESP14` module. Only cutting the power brought them back. An off also fades, over half a
  second on many lamps.

So without `off_for_black` a lamp with one color never gets an off. A black frame is then
the least light it has: blue at level 1 of 255, at `min_dimming`. How dark that is hasn't
been measured, and some lamps may glow.

That avoids the usual cause of the hang, but it may not be enough: in the same report one
lamp with 1.39.1 stopped after a dim command alone. Firmware 1.39.2 is said to mend it.

With `off_for_black=True` a black frame switches the lamp off, and the next color switches
it on. Set it if `fwVersion` in the answer to `getSystemConfig` is not 1.39.1. An effect
that flashes between black and a color then switches the lamp each time. Nobody has
measured what that does over months.

Runs of segments need neither: brightness 0 makes a run dark while the lamp stays on
([seen on a floor light, firmware 1.38.0][segments]). A frame never switches such a lamp off.

`close(blackout=True)` switches every lamp off, also without `off_for_black`: nothing else is sure to
be dark. Leave it out for firmware 1.39.1. The first frame of the next sender switches the lamp on
again.

## Before the first frame

Finding the lamp and asking what it can do is up to you. Each request is one JSON object
in a UDP datagram to port 38899, and the answer comes back to the port that asked.

1. **Find lamps.** Broadcast
   `{"method":"registration","params":{"phoneMac":"AAAAAAAAAAAA","register":false,"phoneIp":"1.2.3.4","id":"1"}}`.
   Every lamp answers with its MAC address in `result.mac`. The values are placeholders, and
   with `register` false nothing is registered
   ([pywizlight's discovery][discovery]).
2. **Leave out what has no color.** `getSystemConfig` answers with `moduleName`, such as
   `ESP25_SHRGB_01`, and `fwVersion`. Plugs, fans and white lamps answer too. The ones with
   color have `RGB` in the second part of the name ([pywizlight's list][library]).
3. **Ask for the limits.** `getModelConfig` answers with `minDimLevel`, for `min_dimming`. Use
   10 if it is missing, or if the lamp answers -32601 (older firmware).
4. **Ask for segments.** `swHead` in the same answer is their number; 0, 1 or nothing is a
   lamp with one color. Whether a strip that was cut reports its new length isn't known, so
   let people change it. Don't send runs to a lamp without segments: one went dark.
5. **Remember what it shows.** `getPilot` answers with the lamp's state, so you can put it
   back. It never has the colors of segments in it.

Runs go out as custom mode 258. If somebody saved a mode of their own there in the WiZ app,
the lamp says yes and shows that one ([seen on a strip][strip]). Delete the mode in the app, or
pass another `scene_id` from 256 to 265 whose place is free.

## Signed requests

Newer firmware can be set to take signed requests only: in the WiZ app under Settings,
Security. It is reported for firmware 1.31 to 1.39. Such a lamp still answers questions, but
refuses every picture. `lamp.refusal` then has the number of the error:

| `refusal` | Meaning |
| --- | --- |
| `None` | The lamp took the last frame it answered, or hasn't answered |
| -32602 | The request isn't signed, or the lamp doesn't take this picture |
| -32605 | The key is wrong, or the clock of this computer is |

There are two ways out, both in the WiZ app:

- Allow all local controls under Settings, Security. Then no key is needed, and any device
  on the network can control the lamp.
- Export the home: Home settings, Integrations, Local integrations. The app makes a link to
  a JSON file, which works for 15 minutes. The file has `udp_signing_key`, 32 hex digits that
  are good for every lamp of the home ([how owners did it][key]).

```python
from led_protocols import WizSender

key = bytes.fromhex("00" * 16)  # in place of the zeros, your home's udp_signing_key
lamp = WizSender("192.0.2.10", key=key)
lamp.send(bytes([255, 100, 0]))
lamp.close()
```

Who has the key controls every lamp of the home, so store it like a password. The sender
puts it in no error, no `repr` and no log.

## On the wire

A color, and the same one signed:

```json
{"method":"setPilot","params":{"state":true,"r":255,"g":100,"b":0,"w":0,"dimming":100}}
{"method":"setPilot","env":"pro","params":{"state":true,"r":255,"g":100,"b":0,"w":0,"dimming":100,"sigTs":1790441723},"hmac":"..."}
```

- **Brightness.** `dimming` is the brightest channel in percent, and the channels are
  scaled up to match: 128, 64, 0 goes out as 251, 125, 0 at 51. Lamps were seen to show mixed
  colors brighter than their channels say, and this keeps a dark color dark. Under
  `min_dimming` the channels get smaller instead.
- **White.** The warm white LEDs are switched off with `w`, as [pywizlight][pywizlight] does.
- **Runs.** `sceneId` and `elm`, with a step of 13 numbers for each run: 0, red, green, blue,
  three zeros, the brightness, four zeros, the width. 12 steps are taken, 13 refused.
- **Signature.** `sigTs` is the time in seconds. `hmac` is the Base64 of the HMAC-SHA256 of
  `params`, keyed with the 16 bytes of the key. It covers the text exactly as it is sent, and
  that text is what any JSON library writes for these values without spaces. So it fits
  whether a lamp checks the text or writes the values out again. A signature 30 seconds old
  was taken, one of 60 seconds refused ([pywizlight 216][signing]).
- **Fades.** A lamp fades to each color at its own speed. Firmware 1.38.0 is said to take
  another time in `trans`; the sender doesn't use it, as nobody knows what other firmware does
  with it.

## Sources

Nothing here is from WiZ. Its [WiZ Pro API reference](https://docs.pro.wizconnected.com/), as it was on
2 January 2027, has nothing about commands on the local network.

- [pywizlight][pywizlight]: the commands, their answers, and the lamps it simulates.
- [setPilot][setpilot], [OpenRGB][openrgb] and [openHAB][openhab]: what a lamp refuses, and how many
  commands it stands.
- Owners' measurements: [segments][segments], [a strip][strip], [video][film], [sleep][sleep],
  [the hang][hang], [the key][key] and [signing][signing].

Which lamp each one saw is in [the simulated lamp's list](../../tests/reference/wiz/SOURCE.md).

[setpilot]: https://github.com/Aaron-Rumpler/setPilot/blob/060d137084c568bb41037691ac10b464ed7eeac3/docs/UDP-API.md
[openrgb]: https://gitlab.com/CalcProgrammer1/OpenRGB/-/blob/a162efbd79b7cf56871ff06a8508844921ed0bf5/Controllers/PhilipsWizController/PhilipsWizController.cpp
[hang]: https://github.com/sbidy/pywizlight/issues/222
[segments]: https://github.com/sbidy/pywizlight/pull/220
[strip]: https://github.com/TechAntohere/WizScreenSyncController/tree/4af3d96b680a9bb22871e62ad10cf25fe5112c83
[film]: https://github.com/Namans12/WizLight/blob/dcff376ea091ddc1af3a9364609e078bf59f782b/docs/measurements/2026-11-18-real-video-and-link.md
[sleep]: https://github.com/Namans12/WizLight/blob/dcff376ea091ddc1af3a9364609e078bf59f782b/docs/measurements/2026-11-13-keep-awake-link.md
[openhab]: https://github.com/openhab/openhab-addons/blob/d07447bb5d1628fe82206e2a7e0e8c1e3a4b8e43/bundles/org.openhab.binding.wiz/README.md
[pywizlight]: https://github.com/sbidy/pywizlight/tree/e5a45481383e785b39e8c4603fbd7164e15124ec
[discovery]: https://github.com/sbidy/pywizlight/blob/e5a45481383e785b39e8c4603fbd7164e15124ec/pywizlight/discovery.py
[library]: https://github.com/sbidy/pywizlight/blob/e5a45481383e785b39e8c4603fbd7164e15124ec/pywizlight/bulblibrary.py
[key]: https://github.com/sbidy/pywizlight/issues/213
[signing]: https://github.com/sbidy/pywizlight/pull/216
