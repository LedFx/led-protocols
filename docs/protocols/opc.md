# Open Pixel Control

`OPCSender` sends Open Pixel Control messages **over UDP**.

Most OPC servers take only TCP. The
[`opc_server.c`](https://github.com/zestyping/openpixelcontrol/blob/f97b10278a13efe835030e12c2392fe2eccbe09f/src/opc_server.c)
of the Open Pixel Control project itself is one of them: it opens a `SOCK_STREAM` socket, so
it never sees what `OPCSender` sends. Check that your server listens on UDP before you
choose this sender. If it doesn't, the lights stay dark, and a later `send` may raise
`ConnectionRefusedError`.

```python
from led_protocols import OPCSender

with OPCSender("192.0.2.10", 100, channel=0) as lights:
    lights.send(bytes(300))  # red, green and blue for each of the 100 LEDs
```

It is used [like every sender](../senders.md). `service_interval` is `None`: a server shows the last
frame until another comes.

| Argument | Default | |
| --- | --- | --- |
| `host` | | The server: a host name, an IPv4 address or an `IPv4Address`. |
| `pixel_count` | | LEDs in a frame, 1 to 21,834. |
| `port` | 7890 | |
| `channel` | 0 | The OPC channel, 0 to 255. |

A frame is one datagram: a header of four bytes (channel, command 0 "set pixel colors", and
the length) and the colors. 21,834 LEDs make 65,506 bytes, the most that fits one datagram.

An array must have the shape `(pixel_count, 3)`. Levels outside 0 to 255
[are clamped](../frames.md#what-becomes-of-a-level).

A frame has 200 ms to go out. After that `send` raises [`OSError`](../errors.md).

## Sources

- The [description of Open Pixel Control](http://openpixelcontrol.org), which has no version, as it
  was on 2 January 2027: the header, the command and the port. It speaks of TCP, so UDP is this
  library's own.
- The project's [server](https://github.com/zestyping/openpixelcontrol/blob/f97b10278a13efe835030e12c2392fe2eccbe09f/src/opc_server.c):
  that it takes only TCP, and what it does with a message. The tests have a
  [simulator](../../tests/reference/opc/SOURCE.md) of it.
