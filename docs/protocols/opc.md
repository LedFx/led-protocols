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

sender = OPCSender(100, destination="192.0.2.10", channel=0)
sender.send(bytes(300))  # red, green and blue for each of the 100 LEDs
sender.close()
```

| Argument | Default | |
| --- | --- | --- |
| `pixel_count` | | LEDs in a frame, 1 to 21,834. |
| `destination` | | The server: a host name, an IPv4 address or an `IPv4Address`. |
| `port` | 7890 | |
| `channel` | 0 | The OPC channel, 0 to 255. |

A frame is one datagram: a header of four bytes (channel, command 0 "set pixel colors", and
the length) and the colors. 21,834 LEDs make 65,506 bytes, the most that fits one datagram.

An array must have the shape `(pixel_count, 3)`. Levels outside 0 to 255
[are clamped](../frames.md#what-becomes-of-a-level). NaN raises `ValueError` and infinity
`OverflowError`, before anything is sent.

A frame has 200 ms to go out. After that `send` raises [`OSError`](../errors.md).
