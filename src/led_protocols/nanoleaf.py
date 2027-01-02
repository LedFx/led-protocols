"""Nanoleaf sender: the colors of all panels in one UDP datagram."""

from led_protocols import _native
from led_protocols._destination import socket_destination
from led_protocols._sender import Host, Sender, _whole_frame, _wire
from led_protocols._validation import _integer
from led_protocols.encoders import _nanoleaf_layout
from led_protocols.frames import Frame


class NanoleafSender(Sender):
    """External control of one Nanoleaf controller, over UDP.

    panel_ids is a tuple with the number of each panel, and a frame has one LED for each,
    in this order. Your program reads them from the controller over HTTP, and turns
    external control on.

    version is the one that it turned on. Version 2 is for every Nanoleaf and takes 8188
    panels. Version 1 is for older Light Panels and takes 255: there the controller's
    answer names the port, which need not be the default.

    The maker asks for at most 10 frames a second. send doesn't keep to that by itself.
    """

    _engine: _native.NanoleafEngine

    def __init__(
        self,
        host: Host,
        panel_ids: tuple[int, ...],
        *,
        port: int = 60222,
        version: int = 2,
    ) -> None:
        _integer(version, "version", 1, 2)
        _integer(port, "port", 1, 65535)
        _nanoleaf_layout(version, panel_ids)
        self._host = host
        self.pixel_count = len(panel_ids)
        wire = _wire.get()
        self._engine = _native.NanoleafEngine(
            socket_destination(host, port),
            version,
            panel_ids,
            wire.mode,
            wire.backend,
            wire.batch_size,
            wire.receiver,
        )

    def send(self, frame: Frame) -> bool:
        """Send one frame. Always True: each frame goes out. See Sender.send()."""
        if not self._engine.send_common(frame):
            self._engine.send(_whole_frame(frame, self.pixel_count, 3, rows=True))
        return True
