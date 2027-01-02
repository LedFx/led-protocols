"""The senders of led-protocols from 0.13 on, called as its documentation does."""

from contextlib import nullcontext
from typing import Protocol
from uuid import UUID

from benchmark.pictures import Given

# Our versions are also compared byte by byte, so this is the same in all of them.
CID = UUID("12345678-1234-1234-1234-123456789abc")
SYNC_UNIVERSE = 63999


class LedSender(Protocol):
    def send(self, frame: Given, /) -> object: ...
    def close(self) -> None: ...


def open_sender(
    protocol: str, leds: int, host: str, discard: bool, sync: bool
) -> LedSender:
    """With discard it makes the packets and doesn't send them, in the way that the
    library's own tests do it."""
    from led_protocols._sender import Wire, _on_wire

    with _on_wire(Wire(mode="discard")) if discard else nullcontext():
        return _sender(protocol, leds, host, sync)


def _sender(protocol: str, leds: int, host: str, sync: bool) -> LedSender:
    from led_protocols import (
        ArtNetSender,
        DDPSender,
        E131Sender,
        OPCSender,
        OSCSender,
        UDPRealtimeSender,
    )

    match protocol:
        case "sacn":
            return E131Sender(
                host,
                leds,
                source_name="benchmark",
                cid=CID,
                sync_universe=SYNC_UNIVERSE if sync else None,
            )
        case "artnet":
            return ArtNetSender(host, leds)
        case "ddp":
            return DDPSender(host, leds)
        case "realtime":
            return UDPRealtimeSender(host, leds)
        case "opc":
            return OPCSender(host, leds)
        case "osc":
            return OSCSender(host, leds)
        case _:
            return OSCSender(host, leds, "/leds", arguments="all")
