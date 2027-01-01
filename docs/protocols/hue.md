# Hue Entertainment

`HueSender` streams to the entertainment area of a Philips Hue bridge. It owns the encrypted
session: DTLS 1.2 with a pre-shared key, and only `TLS_PSK_WITH_AES_128_GCM_SHA256`.

```python
from led_protocols import HueSender

sender = HueSender(
    destination="192.0.2.10",
    psk_identity=b"application-identity",
    client_key=bytes.fromhex("00112233445566778899aabbccddeeff"),
    entertainment_id="12345678-1234-1234-1234-123456789abc",
    channel_ids=(7, 12),  # the bridge's channels, in the order of the frame
)
try:
    sender.connect()
    sender.send(bytes([255, 0, 0, 0, 128, 255]))  # channel 7 red, channel 12 blue
    sender.service()
finally:
    sender.close()
```

The identity and the key here are made up. Your program gets real ones from the bridge, and
over the bridge's HTTPS interface it also starts and stops the entertainment area and asks
which channels it has. `HueSender` does none of that.

| Argument | Default | |
| --- | --- | --- |
| `destination` | | The bridge: a numeric IPv4 or IPv6 address as a string, or an address object. Host names are refused, as nothing is looked up. |
| `psk_identity`, `client_key` | | `bytes`. Decode a hexadecimal key first, as above. |
| `entertainment_id` | | The UUID of the area, as text of 36 characters. |
| `channel_ids` | | A tuple of 1 to 256 different numbers from 0 to 255. |
| `port` | 2100 | |
| `sequence` | 0 | The sequence number in every frame, 0 to 255. It stays the same. |
| `connect_timeout` | 5.0 | Seconds. |
| `send_timeout` | 0.2 | Seconds. |
| `close_timeout` | 0.2 | Seconds. |

256 channels is the limit of the sender. A bridge may take fewer. Keep the identity and the
key out of logs and reports. The sender has its own copies of them.

## The session

Making a sender checks its arguments and opens no socket.

- `connect()` blocks until the session stands or `connect_timeout` is over. Run it in a
  worker thread if your program has an event loop. It does nothing if the session stands.
- `send(frame)` sends one frame. `send_timeout` includes waiting for another thread and the
  copy of the frame, but not the check of the frame in Python before that.
- `service()` reads what the bridge has sent, such as the end of the session. Call it
  regularly while no frames go out. It never waits: it does nothing while another thread uses
  the sender, and reads at most 32 datagrams.
- `close()` ends the session, and also a `connect` or `send` that waits in another thread. A
  second `close` does nothing.
- `connected` and `closed` say how it stands.

A session that failed or was closed can't connect again. Make a new sender. Nothing runs in
the background, and nothing reconnects by itself. That a bridge is silent doesn't prove that
it is gone.

## Levels

Levels must be above -1 and below 256. Others raise
[`ValueError`](../frames.md#what-becomes-of-a-level), and infinity `OverflowError`. If a
frame has several bad levels, the first NaN or infinity decides.

## Errors

| Error | Meaning |
| --- | --- |
| `ValueError`, `TypeError`, `OverflowError` | The sender doesn't take the frame or a setting. |
| `ConnectionError` | There is no session: not connected yet, refused by the bridge, failed or closed. |
| `TimeoutError` | The time was not enough. |
| `OSError` | The socket failed, for example because nothing listens on the port. It has no `errno`. |

After a `TimeoutError`, or another error of the network, the session is over.

## Only the bytes

`led_protocols.encoders.encode_hue(frame, entertainment_id, channel_ids, sequence)` returns
the HueStream message as `bytes` for a DTLS session of your own. It takes any `sequence` from
0 to 255.

```python
from led_protocols.encoders import encode_hue

message = encode_hue(
    bytes([255, 0, 0]), "12345678-1234-1234-1234-123456789abc", (7,), sequence=0
)
```

The tests run the sender against a separate DTLS server made with OpenSSL. They say nothing
about what a real bridge accepts or how fast it is.
