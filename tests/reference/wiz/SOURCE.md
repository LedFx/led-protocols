# WiZ

- Source: https://github.com/sbidy/pywizlight/tree/e5a45481383e785b39e8c4603fbd7164e15124ec (its simulated lamps and its README), and the reports below
- License: MIT; `pywizlight.json` holds packets that it made, and none of its code is copied
- Covers: `setPilot` with a color, a brightness, on and off, and a picture of up to 12 runs of segments; signed requests; the answers
- Checked by: `pywizlight.json`, its packets and the answers of its simulated lamps, which `record.py` makes again, and the reports of owners in `tests/test_reference_wiz.py`
- Leaves out: every other method, white light, other scenes, fades, lamps with two heads, and how the levels look on the LEDs

WiZ publishes neither the firmware nor a description of this protocol. So this lamp is
what people found out from theirs. Where they differ, it does what the strictest one does.

## Seen on a real lamp

| What | Lamp and firmware | Who |
| --- | --- | --- |
| 12 steps are taken, 13 are refused with -32602 | `ESP25_MHORGB_01`, 1.38.0: a strip and a floor light | [WizScreenSyncController][strip], [pywizlight 220][segments] |
| Widths count segments. What is after the last one stays dark | the same two | the same two |
| A step with brightness 0 is dark | the floor light | [pywizlight 220][segments] |
| A mode that was saved in the WiZ app under the same number is shown instead, and the answer is still a yes | the strip | [WizScreenSyncController][strip] |
| Five channels of 0 are an error, not black | `ESP25_SHRGB_01`, 1.38.0 | [setPilot][setpilot] |
| `dimming` under 10 is refused | `ESP24_SHRGB_01`, 1.30.1; `ESP20_DHRGB_01`, 1.29.1 | [wiz-re][wiz-re], [Home Assistant 177502][mobile] |
| `dimming` under 10 is taken: one shows 10, the other goes down to 1 | `ESP24_SHRGB_01` and `ESP25_SHRGB_01`, 1.38.0 | [pywizlight 215][dimming] |
| Without a signature: -32602. With a wrong one: -32605 | `ESP25_SHORGB_01`, 1.31.0 and 1.39.0 | [pywizlight 216][signing] |
| A signature of 30 seconds ago is taken, one of 60 seconds refused, one from the future taken | the same | [pywizlight 216][signing] |
| 30 frames a second and more, none dropped | the strip | [WizScreenSyncController][strip] |
| No answer at all some minutes after an off, until the power is cut | 12 of 12 `ESP03` and `ESP14` lamps, 1.39.1 | [pywizlight 222][hang] |

## Only reported, or a guess of this simulator

- A lamp without segments goes dark on a picture of runs. The report names no model.
- Between 30 and 60 seconds nobody has looked. Here a signature ends after 30.
- Whether a lamp checks the text of `params` or writes its values out again is not known.
  Here both have to come to the same.
- More than 30 frames in a second are refused here. A real lamp more likely drops some,
  or falls behind.
- The hang is at once here, and takes minutes on a real lamp. One lamp of the same report
  also hung after a dim command, without an off. This one doesn't.
- The error for what isn't a request at all follows JSON-RPC.
- `leds` multiplies a level by its brightness. How a lamp mixes them isn't known.

[strip]: https://github.com/TechAntohere/WizScreenSyncController/tree/4af3d96b680a9bb22871e62ad10cf25fe5112c83
[segments]: https://github.com/sbidy/pywizlight/pull/220
[setpilot]: https://github.com/Aaron-Rumpler/setPilot/blob/060d137084c568bb41037691ac10b464ed7eeac3/docs/UDP-API.md
[wiz-re]: https://github.com/alxgmpr/wiz-re/blob/ddc9b400c8f798eca144afce2f076f4373522702/PROTOCOL.md
[mobile]: https://github.com/home-assistant/core/pull/177502
[dimming]: https://github.com/sbidy/pywizlight/pull/215
[signing]: https://github.com/sbidy/pywizlight/pull/216
[hang]: https://github.com/sbidy/pywizlight/issues/222
