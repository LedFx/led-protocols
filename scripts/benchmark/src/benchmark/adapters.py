"""Each sender behind one face: a frame comes as a NumPy array, (LEDs, 3), of uint8 or,
where the name of the sender says so, of float32.

Whatever a library wants instead (bytes, tuples, lists, floats) is made from the array
here, and that is part of the time, as it is for a program that uses the library.
"""

import asyncio
import importlib.util
import socket
from collections.abc import Callable
from typing import TypeVar, override

from benchmark import native
from benchmark.cases import (
    LEDS_PER_UNIVERSE,
    OURS,
    OURS_FLOATS,
    OURS_SYNC,
    PLAIN,
    PLAIN_FLOATS,
    PROTOCOLS,
    SLOWED,
    Case,
)
from benchmark.pictures import Given
from benchmark.plain import PLAIN_SENDERS, Slowed
from benchmark.sender import Nowhere, Sender, timed

T = TypeVar("T")
CHANNELS = LEDS_PER_UNIVERSE * 3


class Ours(Sender):
    def __init__(self, case: Case, host: str, discard: bool) -> None:
        from benchmark import ours, ours_0_12

        old = importlib.util.find_spec("led_protocols.packet_senders") is not None
        self._sender = (ours_0_12 if old else ours).open_sender(
            case.protocol, case.leds, host, discard, sync=case.sender == OURS_SYNC
        )

    def send(self, frame: Given) -> None:
        self._sender.send(frame)

    @override
    def time(self, frames: tuple[Given, Given], loops: int) -> float:
        # It takes the array as it is, so there is nothing to do before its own send().
        return timed(self._sender.send, frames, loops)

    def close(self) -> None:
        self._sender.close()


class Sacn(Sender):
    """flush() sends all universes and then a sync packet, which goes to a multicast
    group also when the universes don't."""

    def __init__(self, case: Case, host: str, discard: bool) -> None:
        from sacn import sACNsender

        self._sender = sACNsender(bind_port=0)
        self._sender.manual_flush = True
        self._outputs = []
        for universe in range(1, universes(case.leds) + 1):
            self._sender.activate_output(universe)
            output = self._sender[universe]
            output.destination = host
            self._outputs.append(output)
        if discard:
            self._sender._sender_handler.socket._socket = Nowhere()

    def send(self, frame: Given) -> None:
        data = frame.tobytes()
        for index, output in enumerate(self._outputs):
            output.dmx_data = tuple(data[index * CHANNELS : (index + 1) * CHANNELS])
        self._sender.flush()

    def close(self) -> None:
        self._sender.stop()


class PyArtNet(Sender):
    """Universes are sent with send_data(), at once. By itself the library sends what
    has changed at most 25 times a second."""

    def __init__(self, case: Case, host: str, discard: bool) -> None:
        from pyartnet import ArtNetNode, SacnNode

        self._loop = asyncio.new_event_loop()
        port = PROTOCOLS[case.protocol].port
        if case.protocol == "sacn":
            node, first = SacnNode.create(host, port), 1
        else:
            node, first = ArtNetNode.create(host, port), 0
        self._node = node
        self._loop.run_until_complete(node.__aenter__())
        self._loop.run_until_complete(node.stop_refresh())
        self._universes = [
            node.add_universe(first + n) for n in range(universes(case.leds))
        ]
        left = case.leds * 3
        self._channels = []
        for universe in self._universes:
            self._channels.append(universe.add_channel(1, min(left, CHANNELS)))
            left -= CHANNELS
        if discard:
            node._socket = Nowhere()

    @override
    def run(self, work: Callable[[], T]) -> T:
        async def inside() -> T:
            return work()

        return self._loop.run_until_complete(inside())

    def send(self, frame: Given) -> None:
        data = frame.tobytes()
        for index, channel in enumerate(self._channels):
            channel.set_values(data[index * CHANNELS : (index + 1) * CHANNELS])
        for universe in self._universes:
            universe.send_data()

    def close(self) -> None:
        self._loop.run_until_complete(self._node.__aexit__(None, None, None))
        self._loop.close()


class StupidArtnet(Sender):
    """One object, with a socket of its own, for each universe."""

    def __init__(self, case: Case, host: str, discard: bool) -> None:
        from stupidArtnet import StupidArtnet as Universe

        self._universes = []
        left = case.leds * 3
        for universe in range(universes(case.leds)):
            self._universes.append(Universe(host, universe, min(left, CHANNELS)))
            left -= CHANNELS
        if discard:
            for universe in self._universes:
                universe.close()
                universe.socket_client = Nowhere()

    def send(self, frame: Given) -> None:
        data = frame.tobytes()
        for index, universe in enumerate(self._universes):
            universe.send(data[index * CHANNELS : (index + 1) * CHANNELS])

    def close(self) -> None:
        for universe in self._universes:
            universe.close()


class AioDdp(Sender):
    """gamma is off, as it would change the levels. send_frame() never waits, so the
    coroutine runs to its end in one step, as it does under an await."""

    def __init__(self, case: Case, host: str, discard: bool) -> None:
        from aioddp import DDPSender, Strip

        self._loop = asyncio.new_event_loop()
        strip = Strip(host, case.leds, gamma=None)
        self._sender = DDPSender(strip, keepalive_interval=None)
        self._loop.run_until_complete(self._sender.open())
        if discard:
            self._sender._transport = Nowhere()

    @override
    def run(self, work: Callable[[], T]) -> T:
        async def inside() -> T:
            return work()

        return self._loop.run_until_complete(inside())

    def send(self, frame: Given) -> None:
        try:
            self._sender.send_frame(frame.tobytes()).send(None)
        except StopIteration:
            return
        raise RuntimeError("send_frame() waited")

    def close(self) -> None:
        self._loop.run_until_complete(self._sender.close())
        self._loop.close()


class OpcPy(Sender):
    def __init__(self, case: Case, host: str, discard: bool) -> None:
        self._client = native.opc_py().Client(f"{host}:7890")
        if discard:
            self._client._socket = Nowhere()

    def send(self, frame: Given) -> None:
        if not self._client.put_pixels(frame.tolist()):
            self.failed += 1

    def close(self) -> None:
        self._client.disconnect()


class PythonOsc(Sender):
    def __init__(self, case: Case, host: str, discard: bool) -> None:
        from pythonosc.udp_client import SimpleUDPClient

        self._client = SimpleUDPClient(host, 9000)
        self._paths = [f"/led/{led}" for led in range(case.leds)]
        self._all = case.protocol == "osc-all"
        if discard:
            self._client._sock.close()
            self._client._sock = Nowhere()

    def send(self, frame: Given) -> None:
        levels = (frame / 255).tolist()
        if self._all:
            self._client.send_message("/leds", levels)
            return
        for path, level in zip(self._paths, levels, strict=True):
            self._client.send_message(path, level)

    def close(self) -> None:
        self._client._sock.close()


class OscPy(Sender):
    def __init__(self, case: Case, host: str, discard: bool) -> None:
        from oscpy.client import OSCClient

        self._client = OSCClient(host, 9000)
        self._client.sock = Nowhere() if discard else _udp()
        self._paths = [f"/led/{led}".encode() for led in range(case.leds)]

    def send(self, frame: Given) -> None:
        levels = (frame / 255).tolist()
        for path, level in zip(self._paths, levels, strict=True):
            self._client.send_message(path, level)

    def close(self) -> None:
        self._client.sock.close()


class Liblo(Sender):
    def __init__(self, case: Case, host: str, discard: bool) -> None:
        import pyliblo3

        self._send = pyliblo3.send
        self._address = pyliblo3.Address(host, 9000)
        self._paths = [f"/led/{led}" for led in range(case.leds)]

    def send(self, frame: Given) -> None:
        levels = (frame / 255).tolist()
        send, address = self._send, self._address
        for path, level in zip(self._paths, levels, strict=True):
            send(address, path, *level)

    def close(self) -> None:
        pass


class Native(Sender):
    """A sender in C or C++, timed in its own code: see native/harness.h."""

    def __init__(self, case: Case, host: str, discard: bool) -> None:
        port = PROTOCOLS[case.protocol].port
        self._library = native.Library(case.sender, case.protocol, host, port)
        self._discard = discard

    def send(self, frame: Given) -> None:
        self.time((frame, frame), 1)

    @override
    def time(self, frames: tuple[Given, Given], loops: int) -> float:
        even, odd = (frame.tobytes() for frame in frames)
        seconds = self._library.time(self._discard, even, odd, loops)
        self.failed = self._library.failed
        return seconds

    def close(self) -> None:
        self._library.close()


def universes(leds: int) -> int:
    return -(-leds // LEDS_PER_UNIVERSE)


def _udp() -> socket.socket:
    return socket.socket(socket.AF_INET, socket.SOCK_DGRAM)


def open_sender(case: Case, host: str, discard: bool = False) -> Sender:
    """The sender of a case. With discard it makes packets and throws them away."""
    plain = PLAIN_SENDERS[case.protocol]
    factories: dict[str, Callable[[Case, str, bool], Sender]] = {
        OURS: Ours,
        OURS_SYNC: Ours,
        OURS_FLOATS: Ours,
        "sacn": Sacn,
        "PyArtNet": PyArtNet,
        "QLC+": Native,
        "OLA": Native,
        "stupidArtnet": StupidArtnet,
        "aioddp": AioDdp,
        PLAIN: plain,
        PLAIN_FLOATS: plain,
        SLOWED: Slowed,
        "opc.py": OpcPy,
        "openpixelcontrol (C)": Native,
        "python-osc": PythonOsc,
        "pyliblo3": Liblo,
        "oscpy": OscPy,
    }
    return factories[case.sender](case, host, discard)
