# Govee

`encode_govee(frame, stretch=True)` returns a frame as the `razer` command of Govee's local
interface. Your program sends these `bytes` to the light over its own UDP socket, and turns
the mode on before.

```python
from led_protocols.encoders import encode_govee

frame = bytes([255, 0, 0, 0, 128, 255])  # two segments
message = encode_govee(frame)
assert message.startswith(b'{"msg": {"cmd": "razer"')
```

A frame has 1 to 255 segments. With `stretch` some lights spread the colors over their whole
length, by what others found out, and the messages recorded from the maker's side have it set.
Levels outside 0 to 255 [are clamped](../frames.md#what-becomes-of-a-level).

Govee has not published this command; the format was found by reverse engineering. The colors
are in base64 within JSON. Decoded, they are 0xBB, the length as two bytes with the high one
first, 0xB0, `stretch`, the number of segments, the colors, and a checksum: all bytes before
it combined with XOR. The length counts the bytes between 0xB0 and the checksum.
