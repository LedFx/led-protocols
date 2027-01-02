# Hue Entertainment

`HueSender` streams to the entertainment area of a Philips Hue bridge. It owns the encrypted
session: DTLS 1.2 with a pre-shared key, and only `TLS_PSK_WITH_AES_128_GCM_SHA256`.

```python
from led_protocols import HueSender

channels = (7, 12)  # the bridge's, in the order of the frame

with HueSender(
    "192.0.2.10",
    channels,
    psk_identity=b"application-identity",
    client_key=bytes.fromhex("00112233445566778899aabbccddeeff"),
    entertainment_id="12345678-1234-1234-1234-123456789abc",
) as area:
    area.send(bytes([255, 0, 0, 0, 128, 255]))  # channel 7 red, channel 12 blue
```

It is used [like every sender](../senders.md), with the numbers of the channels in place of how many
there are, and [it has a session](../senders.md#lights-with-a-session).

The identity and the key here are made up. Your program gets real ones from the bridge, and
over the bridge's HTTPS interface it also starts and stops the entertainment area and asks
which channels it has. `HueSender` does none of that.

| Argument | Default | |
| --- | --- | --- |
| `host` | | The bridge: a numeric IPv4 or IPv6 address as a string, or an address object. Host names are refused, as nothing is looked up. |
| `channel_ids` | | A tuple of 1 to 256 different numbers from 0 to 255. |
| `psk_identity`, `client_key` | | `bytes`. Decode a hexadecimal key first, as above. |
| `entertainment_id` | | The UUID of the area, as text of 36 characters. |
| `port` | 2100 | |
| `sequence` | 0 | The sequence number in every frame, 0 to 255. It stays the same. |
| `send_timeout` | 0.2 | Seconds, more than 0. |
| `close_timeout` | 0.2 | Seconds, more than 0. |

256 channels is the limit of the sender. A bridge may take fewer. Keep the identity and the
key out of logs and reports. The sender puts them in no error and no `repr`. It has a copy of the
key, for the next session, and overwrites that in `close`.

## The session

Making a sender checks its arguments and opens no socket.

- `connect(timeout=5.0)` blocks until the session stands. Run it in a worker thread if your program
  has an event loop. It does nothing if the session stands.
- `send(frame)` sends one frame. `send_timeout` includes waiting for another thread.
- `service()` reads what the bridge has sent, such as the end of the session, and sends the last frame
  again if none went out for a second, which is `service_interval`. So a lost one is mended, and the
  bridge doesn't end the stream. It does nothing while another thread uses the sender.
- `close(blackout=False)` ends the session, and also a `connect` or `send` that waits in another
  thread. It takes `close_timeout` at most, and raises nothing if the bridge is gone.

A bridge stops an area that gets nothing. Its maker's description needs an account. Others write
of ["a few seconds"](https://iotech.blog/posts/philips-hue-entertainment-api/), or send again
[after 9.5](https://github.com/hrdasdominik/hue-entertainment-pykit). One second is our choice.

If the session ends, `send` and `service` raise an `OSError`, and `connected` is `False`. Start the area
again over HTTPS if the bridge has stopped it, and call `connect()` on the same sender. `service()`
then sends the newest frame, so the picture comes back.

Nothing runs in the background, and nothing connects again by itself. That a bridge is silent
doesn't prove that it is gone: `connected` stays `True` until the bridge says goodbye or the system
reports an error.

## Levels

Levels outside 0 to 255 [are clamped](../frames.md#what-becomes-of-a-level).

## Errors

| Error | Meaning |
| --- | --- |
| `ValueError`, `TypeError` | The sender doesn't take the frame or a setting. |
| `RuntimeError` | `connect()` was not called yet, or the sender is closed. |
| `ConnectionError` | The bridge refused the session or has ended it. It is a `ConnectionRefusedError` if nothing listens on the port. |
| `TimeoutError` | The time was not enough. |
| other `OSError` | The system could not send. `errno` says why. |

Unless the sender is closed, `connect()` may be called again. After a `TimeoutError` of `send` look
at `connected` first: if `send` only waited for another thread, the session still stands.

## Only the bytes

`led_protocols.encoders.encode_hue(frame, channel_ids, entertainment_id=..., sequence=0)` returns
the HueStream message as `bytes` for a DTLS session of your own. The arguments are those of
`HueSender`.

```python
from led_protocols.encoders import encode_hue

message = encode_hue(
    bytes([255, 0, 0]), (7,), entertainment_id="12345678-1234-1234-1234-123456789abc"
)
```

The tests run the sender against a separate DTLS server made with OpenSSL. They say nothing
about what a real bridge accepts or how fast it is.
