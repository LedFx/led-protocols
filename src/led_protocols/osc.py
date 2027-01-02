"""Colors as Open Sound Control messages."""

from typing import Literal

from led_protocols._sender import Host, _StatefulSender
from led_protocols._validation import _choice, _integer

OSCArguments = Literal["one", "three", "three_addresses", "all"]


class OSCSender(_StatefulSender):
    """OSC messages with levels from 0.0 to 1.0. No frame goes out twice in a row.

    path: the OSC address. {address} in it becomes the number of the message, which begins
    with first_address. It goes out as UTF-8, but OSC asks for ASCII, so a receiver may
    drop other letters.

    arguments: what a message carries. "three" are red, green and blue of one LED, "one"
    has them in an array, "three_addresses" makes a message for each of them, and "all"
    is one message with an array for every LED. Not every program knows arrays.

    keepalive_interval: seconds after which an unchanged frame is sent again, so that a
    receiver that missed a packet catches up, and one that is gone is found. None never
    repeats a frame.
    """

    _protocol = "osc"

    def __init__(
        self,
        host: Host,
        pixel_count: int,
        path: str = "/led/{address}",
        *,
        port: int = 9000,
        arguments: OSCArguments = "three",
        first_address: int = 0,
        keepalive_interval: float | None = 1.0,
    ) -> None:
        _integer(pixel_count, "pixel_count", 1, 1_000_000)
        if not isinstance(path, str):
            raise TypeError("path must be a str")
        _choice(arguments, "arguments", OSCArguments)
        _integer(first_address, "first_address", 0, 2**63 - 1)
        messages = {"three_addresses": pixel_count * 3, "all": 1}.get(
            arguments, pixel_count
        )
        try:
            paths = [
                path.format(address=first_address + number).encode()
                for number in range(messages)
            ]
        except (ValueError, LookupError, AttributeError) as error:
            raise ValueError(
                "path must be Unicode text, with no placeholder but {address}"
            ) from error
        self._open(host, pixel_count, port, arguments, keepalive_interval, paths=paths)
