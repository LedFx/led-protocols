"""The server of OpenRGB, which hands colors on to the devices of a PC.

A port of NetworkServer::ListenThreadFunction() and
ProcessRequest_RGBController_UpdateLEDs() in NetworkServer.cpp, and of
RGBController::SetColorDescription() in RGBController/RGBController.cpp. Copyright Adam
Honse (CalcProgrammer1) and others, GPL-2.0 or later.
"""

import struct
from collections.abc import Sequence

UPDATE_LEDS = 1050
MAX_PACKET_SIZE = 8 * 1024 * 1024


class OpenRgbServer:
    """A client with a protocol below 6, for which the number of a device is its place."""

    def __init__(self, leds: Sequence[int]) -> None:
        self.refused: list[str] = []
        self.closed = False
        self.devices = [[(0, 0, 0)] * count for count in leds]
        self._buffer = bytearray()

    @property
    def leds(self) -> list[tuple[int, ...]]:
        return [led for device in self.devices for led in device]

    def receive(self, data: bytes) -> None:
        """ListenThreadFunction(): the stream of one connection"""
        self._buffer += data
        while self._buffer and not self.closed:
            magic = bytes(self._buffer[:4])
            if magic != b"ORGB"[: len(magic)]:
                return self._close("magic")
            if len(self._buffer) < 16:
                return None
            device, kind, size = struct.unpack_from("<III", self._buffer, 4)
            if size > MAX_PACKET_SIZE:
                return self._close("too large")
            if len(self._buffer) < 16 + size:
                return None
            payload = bytes(self._buffer[16 : 16 + size])
            del self._buffer[: 16 + size]
            if kind == UPDATE_LEDS:
                self._update_leds(device, payload)
            else:
                self.refused.append(f"request {kind}")
        return None

    def _close(self, reason: str) -> None:
        self.refused.append(reason)
        self.closed = True

    def _update_leds(self, device: int, data: bytes) -> None:
        """ProcessRequest_RGBController_UpdateLEDs(), then SetColorDescription()"""
        if device >= len(self.devices):
            return self.refused.append(f"device {device}")
        if len(data) < 4 or int.from_bytes(data[:4], "little") != len(data):
            return self.refused.append("size")
        if len(data) < 6:
            return self.refused.append("no number of colors")
        count = int.from_bytes(data[4:6], "little")
        # data_size is what follows the size field, and the check counts from there.
        if 2 + 4 * count > len(data) - 4:
            return self.refused.append("fewer colors than it says")
        if count > len(self.devices[device]):
            return self.refused.append("more colors than LEDs")
        for led in range(count):
            red, green, blue, _ = data[6 + 4 * led : 10 + 4 * led]
            self.devices[device][led] = (red, green, blue)
        return None
