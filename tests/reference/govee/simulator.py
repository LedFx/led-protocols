"""A Govee light that takes a color for each segment: the command "razer".

Govee documents its LAN control, but not this command. What is known comes from
programs that use it and from recordings. SOURCE.md names them.
"""

import base64
import json
from functools import reduce
from operator import xor

COLORS = 0xB0
SWITCH = 0xB1


class GoveeLight:
    def __init__(self, leds: int) -> None:
        self.refused: list[str] = []
        self.leds: list[tuple[int, ...]] = [(0, 0, 0)] * leds
        # Whether the light takes colors, and whether it blends them over its length.
        self.switched_on = False
        self.stretch = False

    def receive(self, data: bytes) -> None:
        try:
            message = json.loads(data)["msg"]
            command, payload = message["cmd"], message["data"]
            if command != "razer":
                return self.refused.append(f"command {command}")
            packet = base64.b64decode(payload["pt"], validate=True)
        except (ValueError, KeyError, TypeError):
            return self.refused.append("no message")
        if len(packet) < 5 or packet[0] != 0xBB:
            return self.refused.append("no packet")
        if reduce(xor, packet):
            return self.refused.append("checksum")
        # What the length counts starts behind the command.
        size, kind, content = packet[1] << 8 | packet[2], packet[3], packet[4:-1]
        if size != len(content):
            return self.refused.append("length")
        if kind == SWITCH and size == 1:
            self.switched_on = content[0] == 1
        elif kind == COLORS and size >= 2:
            self._show(content)
        else:
            self.refused.append(f"command {kind:#x}")
        return None

    def _show(self, content: bytes) -> None:
        stretch, count, colors = content[0], content[1], content[2:]
        if not self.switched_on:
            return self.refused.append("colors while it isn't switched on")
        if len(colors) != 3 * count:
            return self.refused.append("count")
        self.stretch = stretch == 1
        for led in range(min(count, len(self.leds))):
            self.leds[led] = tuple(colors[3 * led : 3 * led + 3])
        return None
