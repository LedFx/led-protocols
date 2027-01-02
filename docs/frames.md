# Frames and levels

A frame has the red, green and blue levels of every LED. `led_protocols.Frame` is its type:

- `bytes`, `bytearray` or a `memoryview`: contiguous unsigned bytes, three for each LED.
  The length counts channels, so 100 LEDs are 300 bytes.
- a NumPy array of shape `(LEDs, 3)`, of integers, floats or booleans. Strided arrays and
  arrays in another byte order work too. Complex, object and structured arrays raise
  `ValueError`, other types, such as a list, `TypeError`.

`DDPSender` and `E131Sender` take an array of any shape with the right number of levels. With
[`white_mode="given"`](colors.md) a frame has four for each LED, and so has one for a Twinkly RGBW
light.

A frame of the wrong size raises `ValueError`, and nothing is sent.

## The fastest frames

A frame goes straight to the native code if it is `bytes`, a `bytearray`, a `memoryview`, or a
contiguous NumPy array of `uint8`, `float32` or `float64` in the computer's byte order. All
others, also those of a subclass of `numpy.ndarray`, go through NumPy first. They give the same
result. For a few hundred LEDs that takes longer than sending.

## What becomes of a level

Every protocol has the same rule: a level goes from 0 to 255. What is below becomes 0, and what
is above becomes 255. Floats are cut off, not rounded, so 254.9 becomes 254. Infinity is a level
like any other.

| Level | -1 | 254.9 | 300 | 1e300 | Infinity | -Infinity | NaN |
| --- | --- | --- | --- | --- | --- | --- | --- |
| Sent | 0 | 254 | 255 | 255 | 255 | 0 | `ValueError` |

Every level is checked before anything is sent: a frame with one NaN changes nothing at the
light. `longdouble` and `float16` keep their precision until they become bytes.

OSC sends the same whole numbers [divided by 255](protocols/osc.md#levels).

## Who owns the frame

`send` copies the frame before it works on it, and keeps no reference to yours. Don't
change the frame from another thread while `send` runs. It also has to keep its memory until
`send` returns: don't call `array.resize(..., refcheck=False)` on it from another thread, and
don't close or resize what an array made with `numpy.ndarray(buffer=...)` lies over, such as a
`SharedMemory`. After that it is yours again.
