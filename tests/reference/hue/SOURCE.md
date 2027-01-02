# A Hue entertainment area

- Source: https://github.com/diyhue/diyHue/tree/326ec8df7ec7bb5f2988c3a4596f8b796949b8a0 (`BridgeEmulator/services/entertainment_stream.py` and `entertainment.py`)
- License: Apache-2.0 (the folder `BridgeEmulator`), which goes into a GPL-3.0 project
- And: https://developers.meethue.com/hue-entertainment/hue-entertainment-api/, the maker's description, for the 20 channels that a message may have. It needs a free account.
- Covers: messages of version 2 with RGB colors: the header, the lengths, messages that come in pieces or damaged, and the channels
- Checked by: `recorded.txt`, sixty streams and what diyHue's reader made of them. `record.py` made it.
- Leaves out: version 1, colors as xy and brightness, and how a lamp shows the color

diyHue takes the place of a bridge, since the software of the maker's isn't public. diyHue doesn't look at the sequence number or the area, and reads up to 255 channels. What a bridge does with a message of more than 20 isn't known. This one refuses it.

DTLS isn't part of it. `test_hue_interop.py` has a server with OpenSSL for that.
