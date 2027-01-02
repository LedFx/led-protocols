# OSC

`OSCSender` sends the colors as Open Sound Control messages over UDP, for programs that take
OSC, such as media servers and lighting software.

```python
from led_protocols import OSCSender

with OSCSender("192.0.2.10", 100) as lights:
    lights.send(bytes(300))  # red, green and blue for each of the 100 LEDs
```

It is used [like every sender](../senders.md).

| Argument | Default | |
| --- | --- | --- |
| `host` | | The receiver: a host name, an IPv4 address or an `IPv4Address`. |
| `pixel_count` | | LEDs in a frame, 1 to 1,000,000. |
| `path` | `"/led/{address}"` | The OSC address. `{address}` in it becomes the number of the message. |
| `port` | 9000 | |
| `arguments` | `"three"` | What a message carries, see below. |
| `first_address` | 0 | The number of the first message. |
| `keepalive_interval` | 1.0 | See below. |

| `arguments` | Messages in a frame | Arguments of each |
| --- | --- | --- |
| `"three"` | one for each LED | red, green, blue |
| `"one"` | one for each LED | one array of red, green and blue |
| `"three_addresses"` | one for each channel, three for each LED | one level |
| `"all"` | one | an array of red, green and blue for each LED |

Arrays are optional in OSC 1.0. A program that doesn't know them ignores `"one"` and `"all"`.

`path` is filled in with Python's `path.format(address=...)` when the sender is made. Every
path, and the limit of 65,507 bytes for a datagram, is checked then. A path has to be ASCII, as OSC
asks: receivers drop others without a word. With `"all"` and a
short path that is enough for 3,852 LEDs.

## Frames that don't change

A frame equal to the last one is not sent, until `keepalive_interval` seconds have passed. Then it is sent again, so that a receiver that missed a packet catches up, and one that is
gone is found. `None` never repeats a frame.

`send` returns `True` when something was sent, also if that was only a repeat, and `False`
when the frame was left out as unchanged.

If your program has no new frame, call [`service()`](../senders.md#a-picture-that-stands-still)
every `service_interval` seconds, which is `keepalive_interval`. It sends what an equal frame would
send, and does so after four fifths of that time already, as a call can come a little early.

The first frame is always sent. After a `send` that failed, every frame counts as new.
Frames are compared by their original values: 7.2 after 7.1 is a change, although both are sent
as 7. Equal levels of different types are equal, and so are 0.0 and -0.0. Wider integers than
`uint8`, and a `longdouble` frame that `float64` can't hold exactly, are compared by what they
are sent as.

## Levels

A level is [cut off and clamped](../frames.md#what-becomes-of-a-level) to a whole number from 0
to 255, divided by 255 and sent as a big-endian `float32`. 255 becomes 1.0, and so does 300.

A frame has 200 ms to go out. After that `send` raises [`OSError`](../errors.md).

## Sources

- The [specification of OSC 1.0](https://opensoundcontrol.stanford.edu/spec-1_0.html) of 26 March
  2002: messages, their types, and that arrays are optional. The tests read the messages with a
  [server made from it](../../tests/reference/osc/SOURCE.md).
- OSC knows nothing of LEDs. The addresses, the order of the arguments and levels from 0 to 1 are
  LedFx's own.
