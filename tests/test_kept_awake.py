"""A light that is known to let go after some seconds keeps its picture if the program calls
service() every service_interval, up to a twentieth late, also if one repeat gets lost."""

import random
from collections.abc import Callable, Iterator
from functools import partial

import pytest
from colors import Clock, sent
from hue_support import StrictOracle
from test_hue_sender import make_sender as hue
from test_hue_sender import oracle
from test_yeelight import Setup

from led_protocols import (
    ArtNetLayout,
    ArtNetSender,
    DDPSender,
    E131Layout,
    E131Sender,
    Sender,
    SharedArtNetSender,
    SharedE131Sender,
    UDPRealtimeSender,
)
from led_protocols._sender import Wire, _on_wire

__all__ = ["oracle"]

HOST = "192.0.2.10"
FRAME = bytes([1, 2, 3])
LATE = 1.05
# WLED's default for DDP, Art-Net, sACN and its Hyperion port. For sACN it is also the time
# of the standard, E131_NETWORK_DATA_LOSS_TIMEOUT.
WLED = 2.5
# By its code: dataTimeout() in RawUdpServer.cpp.
HYPERHDR = 3.0
# By the maker's pages on the Entertainment API.
HUE = 10.0
# Measured by others, see docs/protocols/yeelight.md.
YEELIGHT = 40.0

Service = Callable[[], bool]


def _repeats(
    service: Service, clock: Clock, interval: float, seed: int
) -> Iterator[float]:
    """When the picture goes out: the first time by send, and then by service alone."""
    chance = random.Random(seed)
    lateness = [
        lambda: LATE,
        lambda: 1.0,
        lambda: chance.uniform(1, LATE),
    ][seed % 3]
    yield clock.now
    # The calls don't know when the last frame came.
    clock.now += interval * chance.random() * LATE
    for _ in range(40):
        if service():
            yield clock.now
        clock.now += interval * lateness()


def _assert_one_may_get_lost(
    service: Service, clock: Clock, interval: float | None, timeout: float, seed: int
) -> None:
    assert interval is not None
    times = list(_repeats(service, clock, interval, seed))
    assert len(times) > 3
    # Without the one between them.
    longest = max(
        after - before for before, after in zip(times, times[2:], strict=False)
    )
    assert longest < timeout


def _realtime(timeout: int) -> Sender:
    return UDPRealtimeSender(HOST, 1, timeout=timeout)


def _hyperhdr(timeout: int) -> Sender:
    return UDPRealtimeSender(HOST, 1, packet_type="RGB (HyperHDR)", timeout=timeout)


LIGHTS: dict[str, tuple[Callable[[], Sender], float]] = {
    "DDP": (lambda: DDPSender(HOST, 1), WLED),
    "Art-Net": (lambda: ArtNetSender(HOST, 1), WLED),
    "sACN": (lambda: E131Sender(HOST, 1), WLED),
    # Its packet has no timeout, and WLED takes it too.
    "HyperHDR": (lambda: _hyperhdr(2), min(WLED, HYPERHDR)),
    "HyperHDR, 255": (lambda: _hyperhdr(255), min(WLED, HYPERHDR)),
    **{
        f"UDP realtime, {seconds}": (partial(_realtime, seconds), seconds)
        for seconds in (1, 2, 3, 10, 254)
    },
}


@pytest.mark.parametrize("light", LIGHTS)
def test_one_repeat_may_get_lost(light: str) -> None:
    make, timeout = LIGHTS[light]
    for seed in range(60):
        clock = Clock()
        with _on_wire(Wire(mode="discard", clock=clock)):
            sender = make()
        assert sender.send(FRAME)
        _assert_one_may_get_lost(
            sender._engine.service, clock, sender.service_interval, timeout, seed
        )


@pytest.mark.parametrize("make", [SharedArtNetSender, SharedE131Sender])
def test_one_repeat_of_shared_universes_may_get_lost(
    make: type[SharedArtNetSender] | type[SharedE131Sender],
) -> None:
    for seed in range(60):
        clock = Clock()
        with _on_wire(Wire(mode="discard", clock=clock)):
            sender = make(HOST)
        if isinstance(sender, SharedArtNetSender):
            sender.add(ArtNetLayout(1)).fill(FRAME)
        else:
            sender.add(E131Layout(1)).fill(FRAME)
        assert sender.send()
        _assert_one_may_get_lost(
            sender._engine.service, clock, sender.service_interval, WLED, seed
        )


@pytest.mark.hue_oracle
def test_one_repeat_to_a_hue_bridge_may_get_lost(oracle: StrictOracle) -> None:
    clock = Clock()
    with _on_wire(Wire(clock=clock)):
        sender = hue(oracle.port)
    sender.connect()
    for seed in range(6):
        sender.send(FRAME)
        _assert_one_may_get_lost(
            sender._engine.service, clock, sender.service_interval, HUE, seed
        )
    sender.close()


def test_one_keep_alive_of_a_yeelight_session_may_get_lost() -> None:
    for seed in range(9):
        setup = Setup("set_scene")
        clock = Clock()
        clock.now = setup.now

        def service(setup: Setup = setup, clock: Clock = clock) -> bool:
            setup.now = clock.now
            before = _keep_alives(setup)
            setup.sender.service()
            setup.deliver()
            assert setup.sender.connected
            return _keep_alives(setup) > before

        setup.send((1, 2, 3))
        interval = setup.sender.service_interval
        _assert_one_may_get_lost(service, clock, interval, YEELIGHT, seed)


def _keep_alives(setup: Setup) -> int:
    return sum(b"udp_sess_keep_alive" in packet for packet in sent(setup.sender))
