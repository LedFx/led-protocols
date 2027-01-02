# Adalight

`encode_adalight(frame, color_order="RGB")` returns a frame as `bytes` for an Arduino or another
controller that reads Adalight on a serial port. Your program opens the port and writes them.

```python
from led_protocols.encoders import encode_adalight

frame = bytes([255, 0, 0, 0, 128, 255])  # two LEDs
packet = encode_adalight(frame, color_order="GRB")
assert packet[:3] == b"Ada"
```

A frame has 1 to 65,536 LEDs. `color_order` is one of `RGB`, `RBG`, `GRB`, `GBR`, `BRG` and
`BGR`. Levels outside 0 to 255
[are clamped](../frames.md#what-becomes-of-a-level).

The header has the number of LEDs less one, as
[Adafruit's original receiver](https://github.com/adafruit/Adalight/blob/b9d88f8a05e5a3099e9b855cea88b3b29351652c/Arduino/LEDstream/LEDstream.pde#L183-L189)
reads it. LedFx wrote the number itself there before it used this library.

How many frames a second arrive depends on the baud rate of the port. HyperSerial boards take
[AWA](awa.md) instead, which has check bytes.

## Sources

- Adafruit's [LEDstream sketch](https://github.com/adafruit/Adalight/blob/b9d88f8a05e5a3099e9b855cea88b3b29351652c/Arduino/LEDstream/LEDstream.pde),
  the first receiver: the header, its check byte and the order of the bytes. The tests build it.
- [WLED](https://github.com/wled/WLED/blob/3104d5cc867b157d5836928af32085ca66786e32/wled00/wled_serial.cpp)
  16.1.0, which reads the same on its serial port. The tests build that too.
