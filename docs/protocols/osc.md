# OSC

`OSCSender` sends the colors as Open Sound Control messages over UDP, for programs that take
OSC, such as media servers and lighting software.

```python
from led_protocols import OSCSender

sender = OSCSender(
    destination="192.0.2.10",
    port=9000,
    pixel_count=100,
    path="/led/{address}",
    send_type="Three_Arguments",
    keepalive_interval=1.0,
)
sender.send(bytes(300))  # red, green and blue for each of the 100 LEDs
sender.close()
```

| Argument | Default | |
| --- | --- | --- |
| `destination` | | The receiver: a host name, an IPv4 address or an `IPv4Address`. |
| `port` | 9000 | |
| `pixel_count` | | LEDs in a frame, 1 to 1,000,000. |
| `path` | | The OSC address. `{address}` in it becomes the number of the message. |
| `send_type` | | See below. |
| `starting_addr` | 0 | The number of the first message. |
| `keepalive_interval` | `None` | See below. |

| `send_type` | Messages in a frame | Arguments of each |
| --- | --- | --- |
| `One_Argument` | one for each LED | one array of red, green and blue |
| `Three_Arguments` | one for each LED | red, green, blue |
| `Three_Addresses` | one for each channel, three for each LED | one level |
| `All_To_One` | one | an array of red, green and blue for each LED |

`path` is filled in with Python's `path.format(address=...)` when the sender is made. Every
path, and the limit of 65,507 bytes for a datagram, is checked then. With `All_To_One` and a
short path that is enough for 3,852 LEDs.

## Frames that don't change

A frame equal to the last one is not sent. With `keepalive_interval` it is sent again once
more than that many seconds have passed. This finds a receiver that is gone while nothing
changes, and lets one that missed a packet catch up. `None` never repeats a frame.

`send` returns `True` when something was sent, also if that was only a repeat, and `False`
when the frame was left out as unchanged. Its second argument, `now`, is the time in seconds
and defaults to `time.monotonic()`. If you give it, use one clock for all frames.

The first frame is always sent. After a `send` that failed, the same frame counts as new.
Frames are compared by their original values: 7.2 after 7.1 is a change, although both are sent
as 7. Equal levels of different types are equal, and so are 0.0 and -0.0. Wider integers than
`uint8`, and a `longdouble` frame that `float64` can't hold exactly, are compared by what they
are sent as.

## Levels

A level is [cut off and clamped](../frames.md#what-becomes-of-a-level) to a whole number from 0
to 255, divided by 255 and sent as a big-endian `float32`. 255 becomes 1.0, and so does 300.

A frame has 200 ms to go out. After that `send` raises [`OSError`](../errors.md). `close`
sends nothing.
