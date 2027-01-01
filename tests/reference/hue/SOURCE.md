# A Hue entertainment area

- Source: https://github.com/diyhue/diyHue/tree/326ec8df7ec7bb5f2988c3a4596f8b796949b8a0 (`BridgeEmulator/services/entertainment_stream.py` and `entertainment.py`)
- License: Apache-2.0 (the folder `BridgeEmulator`), which goes into a GPL-3.0 project
- Covers: messages of version 2 with RGB colors: the header, the lengths, messages that come in pieces or damaged, and the channels
- Checked by: `recorded.txt`, sixty streams and what diyHue's reader made of them. `record.py` made it.
- Leaves out: version 1, colors as xy and brightness, and how a lamp shows the color

diyHue takes the place of a bridge. The maker's own description needs an account, and the software of its bridge isn't public. diyHue doesn't look at the sequence number or the area. A bridge has at most 20 channels in an area, and diyHue reads up to 255.

DTLS isn't part of it. `test_hue_interop.py` has a server with OpenSSL for that.
