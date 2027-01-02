# OpenRGB

`encode_openrgb(frame, device_id)` returns a frame as the `UPDATELEDS` packet of the OpenRGB
protocol, version 3. Your program opens the TCP connection to the OpenRGB server, agrees on
version 3 with it, and writes the `bytes`.

```python
from led_protocols.encoders import encode_openrgb

frame = bytes([255, 0, 0, 0, 128, 255])  # two LEDs
packet = encode_openrgb(frame, device_id=0)
assert packet[:4] == b"ORGB"
```

A frame has 1 to 65,535 LEDs, and `device_id` is the server's number of the device, 0 to
4,294,967,295. Levels outside 0 to 255
[are clamped](../frames.md#what-becomes-of-a-level).

All numbers in the packet are little-endian. OpenRGB itself copies them from memory as they
are, so a server on a big-endian computer may read them wrongly.

## Sources

- OpenRGB's [description of its SDK](https://gitlab.com/CalcProgrammer1/OpenRGB/-/blob/a162efbd79b7cf56871ff06a8508844921ed0bf5/Documentation/OpenRGBSDK.md),
  which covers versions 0 to 6: the header and the packet.
- OpenRGB's [server](https://gitlab.com/CalcProgrammer1/OpenRGB/-/blob/a162efbd79b7cf56871ff06a8508844921ed0bf5/NetworkServer.cpp)
  at the same commit: what it refuses. The tests have a
  [simulated one](../../tests/reference/openrgb/SOURCE.md).
