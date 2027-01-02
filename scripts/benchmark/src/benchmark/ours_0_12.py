"""The senders of led-protocols 0.12.0, whose calls were different.

The settings are those with which 0.13 sends the same bytes: see ours.py.
"""

import importlib
import time
from collections.abc import Callable
from typing import Protocol, cast

from benchmark.ours import CID, SYNC_UNIVERSE, LedSender
from benchmark.pictures import Given


class _Made(Protocol):
    """A class of 0.12.0. Its senders had another constructor for tests."""

    def __call__(self, *arguments: object, **settings: object) -> object: ...
    def unicast(self, *arguments: object, **settings: object) -> object: ...
    def _test_sender(self, *arguments: object, **settings: object) -> object: ...


class _TimedSender(Protocol):
    def send(self, frame: Given, now: float, /) -> object: ...
    def close(self) -> None: ...


class _Timed:
    """The caller of OSC and UDP realtime had to say what time it is."""

    def __init__(self, sender: _TimedSender) -> None:
        self._sender = sender

    def send(self, frame: Given, /) -> object:
        return self._sender.send(frame, time.monotonic())

    def close(self) -> None:
        self._sender.close()


def _class(module: str, name: str) -> _Made:
    # The types are those of the checkout, which has no such names any more.
    return cast(_Made, getattr(importlib.import_module(module), name))


def open_sender(
    protocol: str, leds: int, host: str, discard: bool, sync: bool
) -> LedSender:
    """With discard it makes the packets and doesn't send them."""
    if protocol == "sacn":
        if not sync:
            raise ValueError("0.12.0 always sends sync packets")
        return _sacn(leds, host, discard)

    def make(name: str, *arguments: object, **settings: object) -> object:
        sender = _class("led_protocols.packet_senders", name)
        if discard:
            return sender._test_sender(*arguments, **settings, mode="discard")
        return sender(*arguments, **settings)

    return _packet_sender(make, protocol, leds, host)


def _sacn(leds: int, host: str, discard: bool) -> LedSender:
    layout = _class("led_protocols.e131", "ChannelLayout")(leds * 3)
    sender = _class("led_protocols.e131", "E131Sender")
    if not discard:
        made = sender.unicast(
            layout,
            host,
            source_name="benchmark",
            cid=CID,
            sync_universe=SYNC_UNIVERSE,
        )
    else:
        made = sender._test_sender(
            layout,
            _class("led_protocols.e131", "E131Destinations").unicast(host),
            source_name="benchmark",
            cid=CID,
            sync_universe=SYNC_UNIVERSE,
            mode="discard",
        )
    return cast(LedSender, made)


def _packet_sender(
    make: Callable[..., object], protocol: str, leds: int, host: str
) -> LedSender:
    match protocol:
        case "artnet":
            made = make(
                "ArtNetSender",
                destination=host,
                port=6454,
                universe=0,
                packet_size=510,
                even_packet_size=True,
                dmx_start_address=1,
                pixel_count=leds,
                pixels_per_device=0,
                pre_amble=b"",
                post_amble=b"",
                rgb_order="RGB",
                white_mode="None",
                broadcast=False,
            )
        case "ddp":
            made = make("DDPSender", leds * 3, destination=host)
        case "opc":
            made = make("OPCSender", leds, destination=host)
        case "realtime":
            made = make(
                "UDPRealtimeSender",
                destination=host,
                pixel_count=leds,
                packet_type="DNRGB",
                timeout=2,
                minimise_traffic=True,
            )
            return _Timed(cast(_TimedSender, made))
        case _:
            made = make(
                "OSCSender",
                destination=host,
                pixel_count=leds,
                path="/led/{address}" if protocol == "osc" else "/leds",
                send_type="Three_Arguments" if protocol == "osc" else "All_To_One",
                keepalive_interval=1.0,
            )
            return _Timed(cast(_TimedSender, made))
    return cast(LedSender, made)
