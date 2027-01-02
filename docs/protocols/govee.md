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

Govee's [guide to its local interface](https://app-h5.govee.com/user-manual/wlan-guide) doesn't have
this command. It has the search for lights, on and off, the brightness, one color for the whole
light, and a question for its state. So everything here about `razer` is what others found out. The
colors
are in base64 within JSON. Decoded, they are 0xBB, the length as two bytes with the high one
first, 0xB0, `stretch`, the number of segments, the colors, and a checksum: all bytes before
it combined with XOR. The length counts the bytes between 0xB0 and the checksum.

## Sources

- Govee's [guide](https://app-h5.govee.com/user-manual/wlan-guide), as it was on 2 January 2027:
  the LAN switch, which has to be on in the app, and the address and ports. It has no command for
  segments.
- [OpenRGB](https://gitlab.com/CalcProgrammer1/OpenRGB/-/blob/a162efbd79b7cf56871ff06a8508844921ed0bf5/Controllers/GoveeController/GoveeController.cpp)
  and [gowl](https://github.com/jaykuroor/gowl/blob/ed062d0c87cc47efca8952773fc31a6b94441c6d/docs/PROTOCOL.md):
  the bytes of the `razer` command, and the one that turns the mode on.
- [Recorded messages](https://github.com/hendriksen-mark/diyhue_test_files/blob/1096f6583147d287f03911c337cbe4eba3568d2a/govee_lan_test/decode_govee_razer.py),
  which the tests read with a [simulated light](../../tests/reference/govee/SOURCE.md).
