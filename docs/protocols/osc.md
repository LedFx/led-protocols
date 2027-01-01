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
Frames are compared by their original values, before any conversion. Equal numbers of
different types are equal, and so are 0.0 and -0.0. The comparison is exact:
`uint64(2**64-1)` differs from `float64(2**64)`, although NumPy may round them to the same.

## Levels

A level is cut to a whole number, divided by 255 and sent as a big-endian `float32`. 255
becomes 1.0. Levels are **not** limited to 0 to 255: 300 becomes 1.176, and -1 becomes
-0.0039. Floats from -2⁶³ up to, but not including, 2⁶³ and integers of 64 bits with a sign
are taken. Others, NaN and infinity raise `ValueError`, and nothing changes.

A frame has 200 ms to go out. After that `send` raises [`OSError`](../errors.md). `close`
sends nothing.
