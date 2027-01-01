# Frames and levels

A frame has the red, green and blue levels of every LED. `led_protocols.Frame` is its type:

- `bytes`, `bytearray` or a `memoryview`: contiguous unsigned bytes, three for each LED.
  The length counts channels, so 100 LEDs are 300 bytes.
- a NumPy array of shape `(LEDs, 3)`, of integers, floats or booleans. Strided arrays and
  arrays in another byte order work too. Complex, object and structured arrays raise
  `ValueError`, other types, such as a list, `TypeError`.

`E131Sender` and `DDPSender` count channels and take an array of any shape with the right
number of them. `TwinklySender` also takes frames of four channels for RGBW lights.

A frame of the wrong size raises `ValueError`, and nothing is sent.

## The fastest frames

A frame goes straight to the native code if it is `bytes`, a `bytearray`, a `memoryview`, or a
contiguous NumPy array of `uint8`, `float32` or `float64` in the computer's byte order. All
others, also those of a subclass of `numpy.ndarray`, go through NumPy first. They give the same
result. For a few hundred LEDs that takes longer than sending.

## What becomes of a level

Floats are cut off, not rounded: 254.9 becomes 254. What happens outside 0 to 255 depends
on the protocol:

| Rule | -1 | 300 | 1e300 | NaN | Infinity | Used by |
| --- | --- | --- | --- | --- | --- | --- |
| wrap | 255 | 44 | 0 | `ValueError` | `ValueError` | DDP, Art-Net, UDP realtime, Adalight, AWA, Govee, OpenRGB, `RGBGather` |
| clamp | 0 | 255 | 255 | `ValueError` | `ValueError`, for OPC `OverflowError` | OPC, LIFX, Nanoleaf, Twinkly, DMX USB Pro, WiZ, Yeelight |
| strict | `ValueError` | `ValueError` | `ValueError` | `ValueError` | `ValueError`, for Hue `OverflowError` | E1.31, Hue |

- **wrap** is the value modulo 256. A float counts from -2³¹ up to, but not including, 2³¹;
  outside of that it becomes 0. Integers of any size keep their low byte. The result is the
  same for every input type and processor, where NumPy's own cast of such a float to
  `uint8` depends on the platform.
- **strict** takes floats between -1 and 256, both excluded, and integers from 0 to 255.
- OSC sends floats, not bytes, and has [a rule of its own](protocols/osc.md#levels).

Every level is checked before anything is sent. A frame with one bad level changes nothing
at the light. `longdouble` and `float16` keep their precision until they become bytes.

If your levels can leave 0 to 255, clip them first (`numpy.clip(frame, 0, 255)`). Then all
protocols agree.

## Who owns the frame

`send` copies the frame before it works on it, and keeps no reference to yours. Don't
change the frame from another thread while `send` runs. After that it is yours again.
