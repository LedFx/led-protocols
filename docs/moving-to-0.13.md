# Moving to 0.13

Version 0.13 makes all senders work alike. Old names are gone, without a transition, so a program
for 0.12 needs these changes. What goes out is the same as before, except where this page says so.

## Levels

[One rule](frames.md#what-becomes-of-a-level) for every protocol: a level outside 0 to 255 becomes
0 or 255. Levels inside are sent as before.

| | -1, 300 and infinity in 0.12 | In 0.13 |
| --- | --- | --- |
| DDP, Art-Net, UDP realtime, Adalight, Govee, OpenRGB, `RGBGather` | -1 was 255, 300 was 44, infinity raised `ValueError` | 0, 255, 255 |
| E1.31, Hue | all three raised `ValueError`, or `OverflowError` for infinity with Hue | 0, 255, 255 |
| OPC, LIFX, Nanoleaf, Twinkly | 0, 255, and `ValueError` or `OverflowError` for infinity | 0, 255, 255 |
| OSC | -0.0039, 1.176, and `ValueError` for infinity | 0.0, 1.0, 1.0 |

AWA, DMX USB Pro, WiZ and Yeelight are new in 0.13 and have the same rule.

- If your program counted on 256 being 0 again, take the level modulo 256 yourself:
  `frame % 256`.
- No sender raises `OverflowError` any more. NaN raises `ValueError` everywhere, as before.

## The color of a LIFX light

Hue and saturation are rounded to the nearest number, where they were rounded down. The hue grows
by up to 2 of 65536 and the saturation by up to 1 of 65535. Brightness stays.

## License

From 0.13 on the library is under [MIT](../LICENSE-MIT) or [Apache-2.0](../LICENSE-APACHE), as you
like. Versions up to 0.12.0 are under GPL-3.0.
