"""The senders of led-protocols, also of its releases as ledfx-senders."""

import importlib
import importlib.util
import inspect
import sys
import time
from typing import Protocol, cast

from benchmark.pictures import Given


class LedSender(Protocol):
    def send(self, frame: Given, /) -> object: ...
    def close(self) -> None: ...


if importlib.util.find_spec("led_protocols") is None:
    # Up to 0.11.0 the package had another name, and little else was different.
    for _module in ("", ".e131", ".packet_senders"):
        sys.modules[f"led_protocols{_module}"] = importlib.import_module(
            f"ledfx_senders{_module}"
        )


class _TimedSender(Protocol):
    def send(self, frame: Given, now: float, /) -> object: ...
    def close(self) -> None: ...


class _Timed:
    """Up to 0.12.0 the caller of OSC and UDP realtime had to say what time it is."""

    def __init__(self, sender: _TimedSender) -> None:
        self._sender = sender

    def send(self, frame: Given, /) -> object:
        return self._sender.send(frame, time.monotonic())

    def close(self) -> None:
        self._sender.close()


def open_sender(
    protocol: str, leds: int, host: str, discard: bool, sync: bool
) -> LedSender:
    """With discard it makes the packets and doesn't send them."""
    if sync:
        return _with_sync(leds, host, discard)
    sender = _discarding(protocol, leds) if discard else _sending(protocol, leds, host)
    now = inspect.signature(sender.send).parameters.get("now")
    if now is not None and now.default is inspect.Parameter.empty:
        return _Timed(cast(_TimedSender, cast(object, sender)))
    return sender


def _with_sync(leds: int, host: str, discard: bool) -> LedSender:
    from led_protocols import e131

    layout = e131.ChannelLayout(leds * 3)
    if not discard:
        return e131.E131Sender.unicast(
            layout, host, source_name="benchmark", sync_universe=63999
        )
    return e131.E131Sender._test_sender(
        layout,
        e131.E131Destinations.unicast(host),
        source_name="benchmark",
        sync_universe=63999,
        mode="discard",
    )


def _sending(protocol: str, leds: int, host: str) -> LedSender:
    from led_protocols import e131
    from led_protocols.packet_senders import (
        ArtNetSender,
        DDPSender,
        OPCSender,
        OSCSender,
        UDPRealtimeSender,
    )

    match protocol:
        case "sacn":
            return e131.E131Sender.unicast(
                e131.ChannelLayout(leds * 3), host, source_name="benchmark"
            )
        case "artnet":
            return ArtNetSender(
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
            return DDPSender(leds * 3, destination=host)
        case "realtime":
            return UDPRealtimeSender(
                destination=host,
                pixel_count=leds,
                packet_type="DNRGB",
                timeout=2,
                minimise_traffic=False,
            )
        case "opc":
            return OPCSender(leds, destination=host)
        case _:
            return OSCSender(
                destination=host,
                pixel_count=leds,
                path="/led/{address}" if protocol == "osc" else "/leds",
                send_type="Three_Arguments" if protocol == "osc" else "All_To_One",
                keepalive_interval=1.0,  # as its documentation has it
            )


def _discarding(protocol: str, leds: int) -> LedSender:
    """The same senders in the mode that the library's own tests use."""
    from led_protocols import e131
    from led_protocols.packet_senders import (
        ArtNetSender,
        DDPSender,
        OPCSender,
        OSCSender,
        UDPRealtimeSender,
    )

    host, mode = "127.0.0.1", "discard"
    match protocol:
        case "sacn":
            return e131.E131Sender._test_sender(
                e131.ChannelLayout(leds * 3),
                e131.E131Destinations.unicast(host),
                source_name="benchmark",
                mode=mode,
            )
        case "artnet":
            return ArtNetSender._test_sender(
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
                mode=mode,
            )
        case "ddp":
            return DDPSender._test_sender(leds * 3, destination=host, mode=mode)
        case "realtime":
            return UDPRealtimeSender._test_sender(
                destination=host,
                pixel_count=leds,
                packet_type="DNRGB",
                timeout=2,
                minimise_traffic=False,
                mode=mode,
            )
        case "opc":
            return OPCSender._test_sender(leds, destination=host, mode=mode)
        case _:
            return OSCSender._test_sender(
                destination=host,
                pixel_count=leds,
                path="/led/{address}" if protocol == "osc" else "/leds",
                send_type="Three_Arguments" if protocol == "osc" else "All_To_One",
                keepalive_interval=1.0,  # as its documentation has it
                mode=mode,
            )
