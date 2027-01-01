# A Twinkly light

- Source: https://github.com/scrool/xled-docs/blob/d1093df87915bb5cac67a9982ccb8895e22f8586/docs/protocol_details.rst
- License: MIT, Copyright Pavol Babinčák and others
- Covers: the three versions of the real-time datagrams, the token, the fragments, and the order of the colors of RGB and RGBW lights
- Checked by: the lengths that the document gives for lights of 105, 210 and 750 LEDs, in `test_the_sizes_of_the_document`
- Leaves out: the login, the real-time mode, and when the light leaves it

The maker doesn't document this protocol. The document is what others found out with real lights. It has no whole datagram as an example, and it doesn't say what a light does with a wrong one. This simulator refuses it.
