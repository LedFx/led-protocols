"""A wrong call gives a ValueError or a TypeError, which names nothing private."""

import inspect
import re
import signal
import socket
import threading
import time
from collections.abc import Callable
from ipaddress import IPv4Address
from uuid import UUID

import pytest

from led_protocols import (
    ArtNetLayout,
    ArtNetSender,
    DDPSender,
    DmxUsbProEncoder,
    DmxUsbProLayout,
    E131Layout,
    E131Sender,
    HueSender,
    LifxSender,
    NanoleafSender,
    OPCSender,
    OSCSender,
    Sender,
    SharedArtNetSender,
    SharedE131Sender,
    TwinklySender,
    UDPRealtimeSender,
    WizSender,
    YeelightSender,
    encoders,
)
from led_protocols._sender import Wire, _on_wire

HOST = "192.0.2.10"
AREA = "12345678-1234-1234-1234-123456789abc"
LIGHT: dict[str, object] = {"host": HOST, "pixel_count": 2}
FRAME = bytes(6)
# What makes each of them, and settings that are right.
RIGHT: dict[Callable[..., object], dict[str, object]] = {
    ArtNetSender: LIGHT,
    DDPSender: LIGHT,
    E131Sender: LIGHT,
    E131Sender.multicast: {"pixel_count": 2},
    HueSender: {
        "host": HOST,
        "channel_ids": (1, 2),
        "psk_identity": b"identity",
        "client_key": bytes(16),
        "entertainment_id": AREA,
    },
    LifxSender: {**LIGHT, "serial": bytes(6)},
    NanoleafSender: {"host": HOST, "panel_ids": (1, 2)},
    OPCSender: LIGHT,
    OSCSender: LIGHT,
    SharedArtNetSender: {"host": HOST},
    SharedE131Sender: {"host": HOST},
    SharedE131Sender.multicast: {},
    TwinklySender: {**LIGHT, "token": bytes(8)},
    UDPRealtimeSender: LIGHT,
    WizSender: {"host": HOST},
    YeelightSender: {"host": HOST, "method": "set_scene"},
    ArtNetLayout: {"pixel_count": 2},
    DmxUsbProLayout: {"pixel_count": 2},
    DmxUsbProEncoder: {},
    E131Layout: {"pixel_count": 2},
    encoders.encode_adalight: {"frame": FRAME},
    encoders.encode_awa: {"frame": FRAME},
    encoders.encode_govee: {"frame": FRAME},
    encoders.encode_hue: {
        "frame": FRAME,
        "channel_ids": (1, 2),
        "entertainment_id": AREA,
    },
    encoders.encode_nanoleaf_anim_data: {"frame": FRAME, "panel_ids": (1, 2)},
    encoders.encode_openrgb: {"frame": FRAME, "device_id": 0},
}
WRONG: list[object] = [
    *(None, True, -1, 0, 5, 2**70, 1.5, float("nan"), "", "x", "é", "{x}", "{}"),
    *(b"", b"x", bytes(16), (), ("x",), (-1,), (None,), [], {}, object()),
]
PRIVATE = re.compile(r"(?<!\w)_[A-Za-z]\w*|\w*Engine\w*")


@pytest.fixture(autouse=True)
def no_network(monkeypatch: pytest.MonkeyPatch) -> None:
    def looked_up(host: str) -> str:
        if host not in (HOST, "0.0.0.0", "127.0.0.1"):
            raise socket.gaierror(f"no address for {host}")
        return host

    monkeypatch.setattr(socket, "gethostbyname", looked_up)


def made(make: Callable[..., object], settings: dict[str, object]) -> object:
    with _on_wire(Wire(mode="capture")):
        return make(**settings)


def error_of(call: Callable[[], object]) -> Exception | None:
    try:
        call()
    except Exception as error:  # noqa: BLE001
        return error
    return None


@pytest.mark.parametrize("make", RIGHT, ids=lambda make: make.__qualname__)
def test_a_wrong_setting_is_a_value_error_or_a_type_error(
    make: Callable[..., object],
) -> None:
    right = RIGHT[make]
    made(make, right)
    settings = [n for n in inspect.signature(make).parameters if n != "_"]
    bad = []
    for name in settings:
        for value in WRONG:
            error = error_of(lambda: made(make, {**right, name: value}))  # noqa: B023
            is_unknown_host = name == "host" and isinstance(error, socket.gaierror)
            if error is not None and (
                not isinstance(error, (ValueError, TypeError))
                and not is_unknown_host
                or PRIVATE.search(str(error))
            ):
                bad.append(f"{name}={value!r}: {error!r}")
    assert bad == []


@pytest.mark.parametrize("make", RIGHT, ids=lambda make: make.__qualname__)
def test_an_error_of_a_call_names_nothing_private(make: Callable[..., object]) -> None:
    right = RIGHT[make]
    bad = []

    def look(what: str, call: Callable[[], object]) -> None:
        error = error_of(call)
        assert error is None or isinstance(
            error, (ValueError, TypeError, RuntimeError)
        ), what
        if PRIVATE.search(str(error)):
            bad.append(f"{what}: {error!r}")

    look("nothing", lambda: make())
    look("old", lambda: make(destination=HOST, pixel_count=2))
    look("unknown", lambda: make(**right, other=1))
    look("positions", lambda: make(*range(30)))
    thing = made(make, right)
    if isinstance(thing, bytes):
        return
    # With the wrong count first, as close() ends it.
    for arguments in ((1, 2, 3, 4), ()):
        for name in dir(thing):
            if name.startswith("_") or not inspect.ismethod(getattr(thing, name)):
                continue
            if name in ("connect", "multicast") and not arguments:
                continue
            method = getattr(thing, name)
            look(f"{name}{arguments}", lambda: method(*arguments))  # noqa: B023
            look(f"{name}(other=1)", lambda: method(other=1))  # noqa: B023
            if name in ("send", "add", "add_universe"):
                for value in WRONG:
                    look(f"{name}({value!r})", lambda: method(value))  # noqa: B023
    assert bad == []


def test_a_wrong_cid_is_a_type_error() -> None:
    wrong: list[object] = ["abc", bytes(16), 0, UUID(int=1).hex]
    for cid in wrong:
        for make in (E131Sender, E131Sender.multicast):
            with pytest.raises(TypeError, match=r"^cid must be a uuid\.UUID$"):
                made(make, {**RIGHT[make], "cid": cid})


def test_add_takes_a_layout_of_its_own_protocol() -> None:
    boxes: dict[str, Callable[..., object]] = {
        "ArtNetLayout": SharedArtNetSender(HOST).add,
        "E131Layout": SharedE131Sender(HOST).add,
        "DmxUsbProLayout": DmxUsbProEncoder().add,
    }
    layouts = [ArtNetLayout(1), E131Layout(1), DmxUsbProLayout(1)]
    for wanted, add in boxes.items():
        for layout in [100, None, "x", *layouts]:
            if type(layout).__name__ != wanted:
                with pytest.raises(TypeError, match=f"^layout must be {wanted}, not "):
                    add(layout)


@pytest.mark.parametrize(
    "path",
    ["/\ud800/{address}", "/led/{addr}", "/led/{}", "/led/{address", "/{address.x}"],
)
def test_a_wrong_osc_path_is_a_value_error(path: str) -> None:
    with pytest.raises(ValueError, match=r"^path must be Unicode text.*\{address\}"):
        OSCSender(HOST, 2, path)


def test_an_osc_path_that_is_no_text_is_a_type_error() -> None:
    wrong: list[object] = [5, None, b"/led/{address}"]
    for path in wrong:
        with pytest.raises(TypeError, match="^path must be a str$"):
            made(OSCSender, {**LIGHT, "path": path})


def test_a_tile_size_that_does_not_fit_names_the_setting_that_was_given() -> None:
    for pixels, name in ((None, "pixel_count"), ((0,) * 82, "source_pixels")):
        with pytest.raises(ValueError, match=f"^{name} must fill whole tiles of 64$"):
            LifxSender(
                HOST, 82, serial=bytes(6), tile_size=(8, 8), source_pixels=pixels
            )


SENDERS = {make: right for make, right in RIGHT.items() if "host" in right}


@pytest.mark.parametrize("make", SENDERS, ids=lambda make: make.__name__)
def test_a_host_that_means_this_computer_is_refused(
    make: Callable[..., object],
) -> None:
    wrong: list[object] = ["", "0.0.0.0", IPv4Address(0)]
    for host in wrong:
        with pytest.raises(ValueError, match="host|IPv4 or IPv6 address"):
            made(make, {**RIGHT[make], "host": host})


def test_a_name_for_this_computer_is_refused(monkeypatch: pytest.MonkeyPatch) -> None:
    def no_light(_: str) -> str:
        return "0.0.0.0"

    monkeypatch.setattr(socket, "gethostbyname", no_light)
    for make in (DDPSender, E131Sender):
        with pytest.raises(ValueError, match=r"^host 0\.0\.0\.0 is not the address"):
            make("0", 1)


@pytest.mark.parametrize("make", SENDERS, ids=lambda make: make.__name__)
def test_connect_checks_its_timeout(make: Callable[..., Sender]) -> None:
    with _on_wire(Wire(mode="capture")):
        sender = make(**RIGHT[make])
    for timeout in (-1, float("nan"), float("inf"), 10**400):
        with pytest.raises(ValueError, match="^timeout must be between 0 and"):
            sender.connect(timeout)
    for wrong in ("x", None, True):
        with pytest.raises(TypeError, match="^timeout must be a number of seconds$"):
            sender.connect(wrong)  # type: ignore[arg-type]
    sender.close()


@pytest.mark.parametrize("make", SENDERS, ids=lambda make: make.__name__)
def test_connect_with_0_does_not_wait(make: Callable[..., Sender]) -> None:
    with _on_wire(Wire(mode="capture")):
        sender = make(**RIGHT[make])
    if make in (HueSender, YeelightSender):
        for _ in range(2):
            with pytest.raises(TimeoutError):
                sender.connect(0)
        assert not sender.connected
    else:
        sender.connect(0)
        assert sender.connected
    sender.close()


class Desk(DDPSender):
    """A program's own sender."""

    def __init__(self, leds: int = 100) -> None:
        super().__init__(HOST, leds)


class Room(SharedE131Sender):
    def __init__(self) -> None:
        super().__init__(HOST)


class Forgetful(E131Sender):
    def __init__(self, *_: object) -> None: ...


def test_a_class_of_the_program_can_have_a_constructor_of_its_own() -> None:
    with _on_wire(Wire(mode="capture")):
        for desk in (Desk(), Desk(5), Desk(leds=5)):
            assert desk.send(bytes(desk.pixel_count * 3))
            assert repr(desk).startswith("Desk('192.0.2.10', ")
            desk.close()
        with Room() as room:
            room.add(E131Layout(1)).fill(bytes(3))
            assert room.send()
        assert repr(Room.multicast()) == "Room.multicast(0 lights)"


def test_a_class_with_the_old_constructor_still_gets_the_good_error() -> None:
    class Plain(DDPSender):
        pass

    make: Callable[..., object] = Plain
    with pytest.raises(TypeError, match="^Plain takes the light's address first: host"):
        make(300, destination=HOST)


def test_a_constructor_that_passes_on_a_wrong_host_gets_a_type_error() -> None:
    class Old(OSCSender):
        def __init__(self, leds: int) -> None:
            super().__init__(leds, 1)  # type: ignore[arg-type]

    with pytest.raises(TypeError, match="^host must be a str or IPv4Address, not int$"):
        Old(5)


def test_a_sender_that_is_only_half_made_says_so() -> None:
    sender = Forgetful()
    calls: list[Callable[[], object]] = [
        lambda: sender.send(bytes(3)),
        sender.service,
        sender.connect,
        sender.close,
        lambda: sender.connected,
        lambda: sender.closed,
        lambda: sender.__enter__(),
    ]
    for call in calls:
        with pytest.raises(RuntimeError, match=r"^Forgetful has to call super\(\)\."):
            call()
    assert not hasattr(sender, "other")
    assert repr(sender) == "<Forgetful without an engine>"


def test_ctrl_c_ends_a_wait_for_the_light_at_once() -> None:
    class Stop(Exception):
        pass

    def stop(*_: object) -> None:
        raise Stop

    before = signal.signal(signal.SIGINT, stop)
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as silent:
            silent.bind(("127.0.0.1", 0))
            port: int = silent.getsockname()[1]
            senders = [
                HueSender(
                    "127.0.0.1",
                    (1,),
                    psk_identity=b"identity",
                    client_key=bytes(16),
                    entertainment_id=AREA,
                    port=port,
                ),
                YeelightSender("127.0.0.1", method="set_scene", port=port),
            ]
            for sender in senders:
                began = time.monotonic()
                timer = threading.Timer(0.1, signal.raise_signal, [signal.SIGINT])
                timer.start()
                with pytest.raises(Stop):
                    sender.connect(30)
                timer.join()
                assert time.monotonic() - began < 15
                sender.close()
                assert sender.closed
    finally:
        signal.signal(signal.SIGINT, before)
