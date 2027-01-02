# RGBGather

Some lights come with a library (SDK) of their maker that does the sending and wants the LEDs
in an order of its own. `RGBGather` puts a frame in that order and returns `bytes`. Signing in,
cutting the frame up and sending it stay with your program.

```python
from led_protocols.encoders import RGBGather

frame = bytes([255, 0, 0, 0, 128, 255])  # two LEDs
reverse = RGBGather((1, 0))  # for each LED of the light, its pixel in the frame
assert reverse.encode(frame) == bytes([0, 128, 255, 255, 0, 0])
```

The order is a tuple that names every pixel of the frame once, 1 to 1,000,000 of them. If the
library wants the colors in another order too, name it, as in
`RGBGather((1, 0), color_order="GRB")`. Both are checked when you make the `RGBGather`, so make it
once and use it for every frame. Levels outside 0 to 255 [are clamped](../frames.md#what-becomes-of-a-level).
