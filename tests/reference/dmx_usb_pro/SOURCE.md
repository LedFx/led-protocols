# DMX USB Pro

The firmware of these boxes is not public, so the box is written from the makers'
documents. A later version may be behind the same address, so each has its checksum.

- Source: [DMX USB Pro API 1.44](https://cdn.enttec.com/pdf/assets/70304/70304_DMX_USB_PRO_API.pdf) of Enttec (document 5929714, SHA-256 `c187befa4d886352cbd18b6dd6b106607b4b37e429927a82188645a1f5692d07`); [ultraDMX Pro User Manual](https://dmxking.com/downloads/ultraDMX%20Pro%20User%20Manual%20(EN).pdf) of DMXking (0080-700-1.1, SHA-256 `8c43280a777c08a02c40a08fcd5fa10f26cb68d2cfc6476d43ea4d9a5ea229da`) for labels 100 and 101; [USB Protocol Extensions](https://wiki.openlighting.org/index.php/USB_Protocol_Extensions) of the Open Lighting Project for labels 77 and 78, to which DMXking's manual refers.
- License: the documents are not copied here, only their facts are used.
- Covers: the format of the messages; the output with label 6, its sizes, its repetition at the set rate and what ends it; labels 3, 4 and 10; labels 77, 78, 100 and 101 of an ultraDMX Pro. The lights are any with a channel for each color, by a chart as in their manuals.
- Checked by: `recorded.json`, which has what two programs for these boxes say to this one, and what they make of its answers. They are [OLA 3f870a7](https://github.com/OpenLightingProject/ola/tree/3f870a79b69e08a8553df360c82635113c192504/plugins/usbpro) (GPL-2.0-or-later) and [QLC+ 20e54a5](https://github.com/mcallegari/qlcplus/tree/20e54a5145d404cf7f98718255ba75ab2b681367/plugins/dmxusb/src) (Apache-2.0). `record.py` compiles their own code and records again. No real box was at hand.
- Leaves out: DMX and RDM input, new firmware, Enttec's Mk2 with its key for the second port, label 99 (how many ports), which QLC+ asks and no document here explains, and DMXking's network settings.

Where the documents are silent, the box does this:

- Bytes that are in no message are dropped until the next start byte. A message with a wrong end byte is dropped with that byte.
- The first picture goes out at once. A later one waits for the next repetition.
- A message that it refuses changes nothing. Enttec says that it ignores those that its firmware doesn't know, and that any other request ends the output.
- User configuration that was never written is zeros.
