# Yeelight

`YeelightSender` streams one color to one light of a Yeelight lamp, over the lamp's UDP
session. `encode_yeelight` makes the same commands for the TCP connection of an older
lamp's music mode.

**Not tried on a real lamp yet.** It was tested with a
[simulated lamp](../../tests/reference/yeelight/SOURCE.md), made from the maker's two
specifications and checked with the maker's own client. If you have a Yeelight, please
[tell us](https://github.com/LedFx/led-protocols/issues) which model it is, and whether this
works.

The lamp needs **"LAN Control"** switched on. Its owner does that in the Yeelight app, on the
lamp's own page in the menu "more"
([Yeelight's instructions](https://www.yeelight.com/faqs/lan_control)). Programs on your
network can't control the lamp without it
([Home Assistant](https://www.home-assistant.io/integrations/yeelight/) asks for the same).

```python
from led_protocols import YeelightSender

lamp = YeelightSender("192.0.2.10", method="set_scene")  # or bg_set_scene or bg_set_rgb
try:
    lamp.connect(timeout=0.5)
    lamp.send(bytes([255, 128, 0]))  # one pixel
except TimeoutError:
    print("No answer. Is LAN Control on?")
lamp.close()
```

It is used [like every sender](../senders.md), but has one LED, and
[it has a session](../senders.md#lights-with-a-session).

| Argument | Default | |
| --- | --- | --- |
| `host` | | The lamp: a host name, an IPv4 address or an `IPv4Address`. |
| `method` | | The lamp's command for a color. |
| `port` | 55444 | |

A lamp has one color, or one at its back. Take the first `method` that it lists as supported:

| `method` | Shows the color | By |
| --- | --- | --- |
| `bg_set_scene` | at the back | color and brightness in one message |
| `bg_set_rgb` | at the back | separate messages for power, brightness and color, only those that change |
| `set_scene` | of the lamp itself | color and brightness in one message |

A lamp for a desk or a ceiling has a white light at the front and the colors at its back. It
lists `set_scene` too, but takes no color there.

## Colors and black

Levels outside 0 to 255 [are clamped](../frames.md#what-becomes-of-a-level). A lamp takes the
hue from the color and how bright it is from a brightness of 1 to 100 percent. So `(128, 64, 0)` goes out as `(255, 128, 0)` at 50
percent. The light is right to 2 levels of 255.

No brightness is black, since the least is 1. Black switches the light off, and the next color
switches it on. The maker's own client has the same command for it. One model says yes to
"off" but ignores it for a second after a color, so a light that is on goes to 1 percent
first, and "off" is sent again 1.2 seconds later.

`close(blackout=True)` does the same, but can't send "off" again. Such a model may stay at 1
percent if it got a color less than a second before.

## Pace

`send` keeps to 20 messages a second on average. After a pause two may go out at once, so that a
program that is late once catches up. It returns `False` when no color goes out: there is no session,
it would be more than 20 a second, or the lamp has this color already. Send the next frame as usual. The lamp answers no frame, so a color that stays is sent again every 1.2 seconds.

If your program has no new frame, call `service()` every 1.5 seconds, which is `service_interval`, or more often. It
sends the newest frame, also one that came too soon, and again if that is due. Both `send` and
`service()` send the keep-alive every 10 seconds and read the answers.

## Finding a lamp

Send this over UDP to 239.255.255.250, port 1982, each line with `\r\n` at its end:

```text
M-SEARCH * HTTP/1.1
HOST: 239.255.255.250:1982
MAN: "ssdp:discover"
ST: wifi_bulb
```

Each lamp answers to the port that asked, with lines like those of HTTP. `Location` has the
address, as `yeelight://192.0.2.10:55443`. `id` stays the same when the address changes. `support`
lists the methods:

- `udp_sess_new`: the lamp has the UDP session. Use `YeelightSender`.
- `set_music` without it: use the music mode.
- `update_leds`: a Cube. Leave it out, see below.

Lamps also announce themselves to the same address and port, with `NOTIFY` instead of
`HTTP/1.1 200 OK`.

## The session

`connect(timeout=5.0)` asks the lamp for a session and waits for the answer. `connect(0)` asks and
doesn't wait: it raises `TimeoutError` at once, and `connected` then tells when the answer is here. The question or the answer can get lost, so the
lamp is asked again after a second, by `connect` itself while it waits and by your next call. It is
never asked more often, as each question can open another session. So a program with a loop of its
own needs no more than this:

```python
import contextlib
import time

from led_protocols import YeelightSender

lamp = YeelightSender("192.0.2.10", method="set_scene")
for frame in (bytes([255, 128, 0]), bytes([0, 128, 255])):
    if not lamp.connected:
        with contextlib.suppress(TimeoutError):
            lamp.connect(0)
    lamp.send(frame)  # False as long as there is no session
    time.sleep(0.05)
lamp.close()
```

A lamp has four sessions. A fifth replaces the oldest, and a lamp that lost power has none. It
then ignores the frames without a word. `connected` is `False` when two keep-alives in a row had no
answer, so about 20 seconds later. The specification opens a new session after more than 4, the
maker's client after 3. Until the new session is here, frames go on in the old one. `service()` then
sends the newest frame again, whole.

`connected` never raises. If the system reports that the lamp can't be reached, it is `False`, and the
next call raises [the error](../errors.md).

These are the messages, to UDP port 55444 and back:

```text
{"id":1,"method":"udp_sess_new","params":[]}
{"id":1,"method":"udp_sess_token","params":{"token":"1420cc0cfd377cf441181585db77611c"}}
{"id":2,"method":"set_scene","params":["color",16744448,100,0,"sudden"],"token":"1420cc0c..."}
{"id":3,"method":"udp_sess_keep_alive","params":["keeplive_interval","10"],"token":"1420cc0c..."}
{"id":3,"result":["ok"],"token":"1420cc0cfd377cf441181585db77611c"}
```

**The sender opens its own session**, on purpose. A token works only from the socket that asked
for it, by what others found, so one that your program got on a socket of its own would be of no
use here, and no argument takes one. The token stands in no `repr` and
no error message.

## Music mode

An ordinary connection to TCP port 55443 takes 60 commands a minute. In music mode the lamp
connects back to your program, and there is no limit:

1. Listen on a TCP port that the lamp can reach. A firewall may block it.
2. Connect to the lamp's port 55443 and send
   `{"id":1,"method":"set_music","params":[1,"192.0.2.2",54321]}` with your own address and port,
   and `\r\n` at its end.
3. Accept the lamp's connection, and write the lines to it:

```python
from led_protocols.encoders import encode_yeelight

lines = encode_yeelight(bytes([255, 128, 0]), method="set_scene")
# b'{"id":1,"method":"set_scene","params":["color",16744448,100]}\r\n'
```

Keep a pace, and leave out colors that have not changed. Black is the light at 1 percent
here: the lamp is reported to end its music mode when it is switched off. If you want that,
set `off_for_black=True`, and start again from step 2 for the next color.

## What is known

| | | From |
| --- | --- | --- |
| Brightness 1 to 100, color up to 16,777,215, set only while the lamp is on, a scene switches it on | specified | [Specification](https://www.yeelight.com/download/Yeelight_Inter-Operation_Spec.pdf), 4.1 |
| 60 commands a minute on a TCP connection, 144 on all, none in music mode | specified | the same, 4 and 4.1 |
| 4 sessions, a keep-alive every 10 seconds, no answer to frames | specified | [UDP extension](https://github.com/Yeelight/Yeelight-Chroma-Connector/blob/769a616b9012877baf7fa3df426b38ca6697a167/Yeelight_Inter_Operation_Spec_UDP_R2_en.pdf) |
| A scene with a duration and an effect, and "off" | the maker's client | [CUdpLight.cpp](https://github.com/Yeelight/Yeelight-Chroma-Connector/blob/769a616b9012877baf7fa3df426b38ca6697a167/ChromaBroadcastSampleApplication/CUdpLight.cpp) |
| 20 messages a second without a loss | measured by others, on one light bar (lamp15) | [YeelightBar](https://github.com/Keprun/YeelightBar/blob/3d91d82f9207c4aabf41fc0a39fdb4dd2e3d9e8d/PROTOCOL.md) |
| 30 a second answered, half of 40 lost | measured by others, on Cube Lites | [yeelight-cube-ha](https://github.com/Max-src/yeelight-cube-ha/blob/768a30477dc4650b0a713aabbdbe676d53b6c319/custom_components/yeelight_cube/udp_session.py) |
| A token works only from the socket that asked | measured by others, on Cube Lites | the same, and [cube-lite-ddp](https://github.com/mjaksn/toolshed/blob/67780546a4a4119a62f5d76781c408a31ca39ae1/cube-lite-ddp/cube_lite_ddp.py) |
| A session ends about 40 seconds after the last keep-alive | measured by others, on a Cube Lite | cube-lite-ddp |
| A dark color does not dim | measured by others | [OpenRGB](https://gitlab.com/CalcProgrammer1/OpenRGB/-/blob/a162efbd79b7cf56871ff06a8508844921ed0bf5/Controllers/YeelightController/YeelightController.cpp), [yeelight-ambilight](https://github.com/r1st0r/yeelight-ambilight/tree/ce159df25c7b5cb411eb2a2eef0f82618696aace) |
| Power and brightness ignored for 1.05 seconds after a color | measured by others, on lamp15 and with `set_segment_rgb` | yeelight-ambilight |
| "Off" ends the music mode | reported | [Hyperion](https://github.com/hyperion-project/hyperion.ng/blob/2ad23e8296cdc4e100af30cca120d1f7ee5a299f/libsrc/leddevice/dev_net/LedDeviceYeelight.cpp), [HyperHDR](https://github.com/awawa-dev/HyperHDR/blob/56912d746cebd3c7fa78186991574758554cce7c/sources/led-drivers/net/DriverNetYeelight.cpp) |
| The same pace for every other lamp, and a refresh every 1.2 seconds | a guess | |

## Left out

These are left out on purpose, not forgotten.

**The Cubes.** Cube Lites were [reported to hang](https://github.com/Max-src/yeelight-cube-ha/blob/768a30477dc4650b0a713aabbdbe676d53b6c319/CHANGELOG.md)
within 100 minutes at 5 frames a second. Two or three a second ran for a night, which
is too slow to follow music.

**The two halves of the light bar.** `set_segment_rgb` is in neither of the maker's documents.
It has no brightness, and each such message was measured to bring the bar back to full
strength, so a dark frame would light the wall.

**The first version of the session**, `udp_new`, which the maker's client still knows. No
document describes it.

## Sources

- Yeelight's [Inter-Operation Specification](https://www.yeelight.com/download/Yeelight_Inter-Operation_Spec.pdf),
  the copy whose SHA-256 starts with `9f454a97`: the commands, their limits, and how to find a lamp.
- Yeelight's [extension for UDP](https://github.com/Yeelight/Yeelight-Chroma-Connector/blob/769a616b9012877baf7fa3df426b38ca6697a167/Yeelight_Inter_Operation_Spec_UDP_R2_en.pdf),
  R2: the session, its token and the keep-alive.
- Yeelight's own [client](https://github.com/Yeelight/Yeelight-Chroma-Connector/blob/769a616b9012877baf7fa3df426b38ca6697a167/ChromaBroadcastSampleApplication/CUdpLight.cpp):
  what neither document says about scenes. The tests run it against the
  [simulated lamp](../../tests/reference/yeelight/SOURCE.md).
- What others measured is in [the table above](#what-is-known), each with its link.
