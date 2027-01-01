# A Govee light

- Source: https://gitlab.com/CalcProgrammer1/OpenRGB/-/blob/a162efbd79b7cf56871ff06a8508844921ed0bf5/Controllers/GoveeController/GoveeController.cpp (the layout of the packets), https://github.com/hendriksen-mark/diyhue_test_files/blob/1096f6583147d287f03911c337cbe4eba3568d2a/govee_lan_test/decode_govee_razer.py (recorded messages), https://github.com/jaykuroor/gowl/blob/ed062d0c87cc47efca8952773fc31a6b94441c6d/docs/PROTOCOL.md (the same layout, and when a light takes it)
- License: GPL-2.0 or later (OpenRGB), none given (the recordings), MIT (gowl). Nothing of them is copied here but the bytes of two recorded messages.
- Covers: the message around the packet, its length, checksum and commands, and a color for each segment
- Checked by: two recorded messages, in `test_the_simulator_reads_recorded_messages`
- Leaves out: how the light blends the colors over its length, how long it waits for the next frame, and the commands of Govee's documented LAN control

Govee doesn't document the command "razer", and no light's own software is public. So this simulator is only as good as what others found out. All three sources agree on the layout. What a real light does with a wrong packet isn't known. This one refuses it.
