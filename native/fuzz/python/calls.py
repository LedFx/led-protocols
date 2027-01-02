"""Random calls of the library from Python: every sender and encoder, with every kind of frame.

One input of the fuzzer is one run(). A frame that is valid in some form has to give the
same packets as its plain bytes give a second sender, and for the simple protocols those of
a model here. Any other frame has to raise an ordinary exception. A Rust panic comes as a
BaseException, which nothing here catches.

The extension is built into the program that runs this: see embed.rs.
"""

import array
import ctypes
import mmap
import random
import sys
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass
from functools import partial
from typing import Protocol, cast
from uuid import UUID

import numpy as np

from led_protocols import (
    ArtNetSender,
    DDPSender,
    DmxUsbProEncoder,
    LifxSender,
    NanoleafSender,
    OPCSender,
    OSCSender,
    TwinklySender,
    UDPRealtimeSender,
    WizSender,
    YeelightSender,
    _native,
    encoders,
)
from led_protocols.artnet import ArtNetLayout, ArtNetPart, SharedArtNetSender
from led_protocols.dmx_usb_pro import DmxUsbProLayout
from led_protocols.e131 import ChannelLayout, E131Destinations, E131Sender
from led_protocols.frames import Frame

# What a wrong frame or a closed sender may raise.
ORDINARY = (ValueError, TypeError, OSError, RuntimeError, OverflowError, BufferError)
ORDERS = ("RGB", "RBG", "GRB", "GBR", "BRG", "BGR")
WHITES = ("None", "Zero", "Brighter", "Accurate")
HOST = "127.0.0.1"


class Source:
    """The fuzzer's bytes as numbers. Zeros once they are used up."""

    def __init__(self, data: bytes, at: int = 0) -> None:
        self.data = data
        self.at = at

    def byte(self) -> int:
        self.at += 1
        return self.data[self.at - 1] if self.at <= len(self.data) else 0

    def below(self, limit: int) -> int:
        number = self.byte()
        if limit > 256:
            number = number << 8 | self.byte()
        return number % limit

    def take(self, count: int) -> bytes:
        """So many bytes: the next ones again and again."""
        some = self.data[self.at : self.at + min(count, 48)] or b"\x00"
        self.at += len(some)
        return (some * (count // len(some) + 1))[:count]


@dataclass
class Light:
    """A sender or encoder of any protocol."""

    pixels: int
    send: Callable[[Frame], object]
    packets: Callable[[], list[bytes]]
    close: Callable[[], object]
    # The packets for these levels, if they are simple to say.
    model: Callable[[bytes], list[bytes]] | None = None
    # Whether only whole levels give the same as bytes.
    whole_levels: bool = False
    # Whether the time decides which frames go out after the first.
    paced: bool = False
    # The extension without the checks in Python, which takes any numeric kind and count.
    native: Callable[[object, int, int], object] | None = None


def colored(levels: bytes, order: str, white: str) -> bytes:
    out = bytearray()
    for at in range(0, len(levels), 3):
        led = levels[at : at + 3]
        least = min(led)
        less = least if white == "Accurate" else 0
        out += bytes(led["RGB".index(color)] - less for color in order)
        if white != "None":
            out.append(0 if white == "Zero" else least)
    return bytes(out)


class Engine(Protocol):
    """A sender of the extension that keeps its packets instead of sending them."""

    def captures(self) -> list[tuple[bytes, str]]: ...


def captured(engine: Engine) -> list[bytes]:
    return [packet for packet, _ in engine.captures()]


def count_of(s: Source, most: int) -> int:
    """Mostly few LEDs, where the edges of kernels and packets are."""
    return 1 + (s.below(40) if s.byte() % 4 else s.below(most)) % most


def ddp(s: Source) -> Light:
    pixels, order, white = count_of(s, 2000), ORDERS[s.below(6)], WHITES[s.below(4)]
    sender = DDPSender._test_sender(
        pixels * 3, destination=HOST, mode="capture", rgb_order=order, white_mode=white
    )

    def model(levels: bytes) -> list[bytes]:
        data = colored(levels, order, white)
        kind = 0x0B if white == "None" else 0x1B
        packets = []
        for at in range(0, len(data), 1440):
            part = data[at : at + 1440]
            last = at + 1440 >= len(data)
            head = bytes([0x41 if last else 0x40, 0, kind, 1])
            packets.append(
                head + at.to_bytes(4, "big") + len(part).to_bytes(2, "big") + part
            )
        return packets

    def packets() -> list[bytes]:
        # Without the sequence number.
        return [p[:1] + b"\0" + p[2:] for p in captured(sender._engine)]

    return Light(
        pixels,
        sender.send,
        packets,
        sender.close,
        model,
        native=lambda f, kind, count: sender._engine.send(f),
    )


def opc(s: Source) -> Light:
    pixels = count_of(s, 21834)
    sender = OPCSender._test_sender(pixels, destination=HOST, mode="capture", channel=7)
    return Light(
        pixels,
        sender.send,
        partial(captured, sender._engine),
        sender.close,
        lambda levels: [b"\x07\0" + len(levels).to_bytes(2, "big") + levels],
        native=lambda f, kind, count: sender._engine.send(f),
    )


def realtime(s: Source) -> Light:
    kinds = {"DRGB": 486, "WARLS": 255, "DRGBW": 364, "DNRGB": 2000}
    kinds |= {"adaptive_smallest": 255, "RGB (HyperHDR)": 500}
    kind = list(kinds)[s.below(len(kinds))]
    pixels, order, white = (
        count_of(s, kinds[kind]),
        ORDERS[s.below(6)],
        WHITES[s.below(4)],
    )
    minimise = bool(s.byte() & 1)
    sender = UDPRealtimeSender._test_sender(
        destination=HOST,
        pixel_count=pixels,
        packet_type=kind,
        timeout=3,
        minimise_traffic=minimise,
        rgb_order=order,
        white_mode=white,
        mode="capture",
    )
    model: Callable[[bytes], list[bytes]] | None = None
    if kind == "DRGB" and not minimise:
        model = lambda levels: [b"\x02\x03" + colored(levels, order, "None")]
    return Light(
        pixels,
        sender.send,
        partial(captured, sender._engine),
        sender.close,
        model,
        # A change too small for the bytes is one too.
        whole_levels=minimise or kind in ("WARLS", "adaptive_smallest"),
        native=lambda f, kind, count: sender._engine.send(f, kind, None),
    )


def osc(s: Source) -> Light:
    kind = ("One_Argument", "Three_Arguments", "Three_Addresses", "All_To_One")[
        s.below(4)
    ]
    pixels = count_of(s, 300)
    sender = OSCSender._test_sender(
        destination=HOST,
        pixel_count=pixels,
        path="/led/{address}",
        send_type=kind,
        mode="capture",
    )
    return Light(
        pixels,
        sender.send,
        partial(captured, sender._engine),
        sender.close,
        whole_levels=True,
        native=lambda f, kind, count: sender._engine.send(f, kind, 1.0),
    )


def artnet(s: Source) -> Light:
    pixels, order, white = count_of(s, 1500), ORDERS[s.below(6)], WHITES[s.below(4)]
    size, start, group = 1 + s.below(512), 1 + s.below(512), s.below(20)
    before, after = s.take(s.below(4)), s.take(s.below(4))
    sender = ArtNetSender._test_sender(
        destination=HOST,
        port=6454,
        universe=1,
        packet_size=size,
        even_packet_size=True,
        dmx_start_address=start,
        pixel_count=pixels,
        pixels_per_device=group,
        pre_amble=before,
        post_amble=after,
        rgb_order=order,
        white_mode=white,
        broadcast=False,
        mode="capture",
    )

    def model(levels: bytes) -> list[bytes]:
        data, width = colored(levels, order, white), 3 if white == "None" else 4
        each = (group if 0 < group <= pixels else pixels) * width
        channels = bytearray(start - 1)
        for at in range(0, len(data) // each * each, each):
            channels += before + data[at : at + each] + after
        packets = []
        for number, at in enumerate(range(0, len(channels), size)):
            wire = max(size + size % 2, 2)
            part = bytes(channels[at : at + size]).ljust(wire, b"\0")
            head = b"Art-Net\0\x00\x50\x00\x0e\0\0" + (1 + number).to_bytes(2, "little")
            packets.append(head + wire.to_bytes(2, "big") + part)
        return packets

    def packets() -> list[bytes]:
        return [p[:12] + b"\0" + p[13:] for p in captured(sender._engine)]

    return Light(
        pixels,
        sender.send,
        packets,
        partial(sender.close, False),
        model,
        # White comes out of the floats before they become bytes.
        whole_levels=white == "Accurate",
        native=lambda f, kind, count: sender._part.send(f, kind),
    )


def e131(s: Source) -> Light:
    pixels, order, white = count_of(s, 1500), ORDERS[s.below(6)], WHITES[s.below(4)]
    layout = ChannelLayout(
        pixels * 3,
        universe_size=1 + s.below(512),
        channel_offset=s.below(600),
        pixels_per_device=s.below(20),
        pre_amble=s.take(s.below(4)),
        post_amble=s.take(s.below(4)),
        rgb_order=order,
        white_mode=white,
    )
    sender = E131Sender._test_sender(
        layout,
        E131Destinations.unicast(HOST),
        source_name="fuzz",
        mode="capture",
        cid=UUID(int=1),
        sync_universe=63999 if s.byte() & 1 else None,
        clock=lambda: 1.0,
    )
    return Light(
        pixels,
        sender.send,
        partial(captured, sender._engine),
        sender.close,
        native=lambda f, kind, count: sender._part.send(f, 1.0),
    )


def nanoleaf(s: Source) -> Light:
    version = 1 + s.below(2)
    pixels = count_of(s, 255 if version == 1 else 1000)
    sender = NanoleafSender._test_sender(
        destination=HOST,
        port=60222,
        version=version,
        panel_ids=tuple(range(pixels)),
        mode="capture",
    )
    return Light(pixels, sender.send, partial(captured, sender._engine), sender.close)


def twinkly(s: Source) -> Light:
    pixels = count_of(s, 600)
    sources = tuple(s.below(pixels) for _ in range(1 + s.below(min(pixels, 200))))
    if s.byte() & 1:
        sources = tuple(range(pixels))
    version = 1 + s.below(3) if len(sources) < 256 else 3
    order = ((0, 1, 2), (2, 0, 1))[s.below(2)]
    sender = TwinklySender._test_sender(
        version=version,
        token=b"12345678",
        pixel_count=pixels,
        source_pixels=sources,
        channel_order=order,
    )
    return Light(
        pixels,
        sender.send,
        partial(captured, sender._engine),
        sender.close,
        native=lambda f, kind, count: sender._engine.send(f, kind),
    )


def lifx(s: Source) -> Light:
    pixels = count_of(s, 500)
    tile = (1 + s.below(64), 1 + s.below(20)) if s.byte() & 1 else None
    leds = tile[0] * tile[1] * (1 + s.below(3)) if tile else 1 + s.below(300)
    choices = s.take(leds)
    sender = LifxSender._test_sender(
        serial=b"123456",
        source=2,
        tile_size=tile,
        pixel_count=pixels,
        source_pixels=tuple(None if c == 255 else c % pixels for c in choices),
    )
    return Light(
        pixels,
        sender.send,
        partial(captured, sender._engine),
        sender.close,
        paced=True,
        native=lambda f, kind, count: sender._engine.send(f, kind),
    )


def wiz(s: Source) -> Light:
    runs = s.below(13)
    sender = WizSender._test_sender(
        run_widths=(1,) * runs or None, off_for_black=bool(s.byte() & 1)
    )
    packets = partial(captured, sender._engine)
    return Light(max(runs, 1), sender.send, packets, sender.close, paced=True)


def yeelight(s: Source) -> Light:
    methods = ("set_scene", "bg_set_scene", "bg_set_rgb")
    sender = YeelightSender._test_sender(method=methods[s.below(3)], clock=lambda: 1.0)
    sender.open_session()
    sender._engine._test_answer(
        b'{"method":"udp_sess_token","params":{"token":"' + b"0aF9" * 8 + b'"}}'
    )
    packets = partial(captured, sender._engine)
    return Light(1, sender.send, packets, sender.close, paced=True)


def dmx_usb_pro(s: Source) -> Light:
    encoder = DmxUsbProEncoder(ports=2)
    pixels = 1 + s.below(100)
    layout = DmxUsbProLayout(
        pixel_count=pixels,
        port=1 + s.below(2),
        dmx_start_address=1 + s.below(100),
        rgb_order=ORDERS[s.below(6)],
        white_mode=WHITES[s.below(4)],
    )
    part = encoder.add(layout)
    return Light(pixels, part.fill, lambda: [encoder.encode()], part.remove)


def encoder(s: Source) -> Light:
    pixels, order, sent = 1 + s.below(256), ORDERS[s.below(6)], list[bytes]()
    which = s.below(7)
    ids = tuple(range(pixels))
    white = WHITES[s.below(4)]
    permutation = tuple(reversed(ids))
    gather = encoders.RGBGather(permutation)
    of_protocol: tuple[Callable[[Frame], bytes], ...] = (
        lambda f: encoders.encode_adalight(f, order),
        lambda f: encoders.encode_awa(f, order, white_mode=white),
        lambda f: encoders.encode_openrgb(f, 9),
        lambda f: encoders.encode_hue(f, str(UUID(int=7)), ids, 1),
        lambda f: encoders.encode_govee(f, True) if pixels < 256 else b"",
        lambda f: encoders.encode_nanoleaf_anim_data(f, 2, ids).encode(),
        gather.encode,
    )
    encode = of_protocol[which]
    model: Callable[[bytes], list[bytes]] | None = None
    if which == 0:
        high, low = divmod(pixels - 1, 256)
        head = b"Ada" + bytes([high, low, high ^ low ^ 0x55])
        model = lambda levels: [head + colored(levels, order, "None")]
    elif which == 2:
        size = (pixels * 4 + 6).to_bytes(4, "little")
        start = b"ORGB\x09\0\0\0\x1a\x04\0\0" + size * 2 + pixels.to_bytes(2, "little")
        model = lambda levels: [start + colored(levels, "RGB", "Zero")]
    elif which == 6:
        model = lambda levels: [
            b"".join(levels[i * 3 : i * 3 + 3] for i in permutation)
        ]

    def send(frame: Frame) -> None:
        sent.append(encode(frame))

    def call(frame: object, kind: int, count: int) -> object:
        identifier = str(UUID(int=7)).encode()
        return (
            lambda: _native.encode_adalight(frame, kind, count, order),
            lambda: _native.encode_awa(frame, kind, count, order, white, None),
            lambda: _native.encode_openrgb(frame, kind, count, 9),
            lambda: _native.encode_hue(frame, kind, count, identifier, ids, 1),
            lambda: _native.encode_govee(frame, kind, count, True),
            lambda: _native.encode_nanoleaf_anim_data(frame, kind, count, 2, ids),
            lambda: gather._engine.encode(frame, kind),
        )[which]()

    return Light(pixels, send, lambda: list(sent), lambda: None, model, native=call)


LIGHTS = (
    ddp,
    opc,
    realtime,
    osc,
    artnet,
    e131,
    nanoleaf,
    twinkly,
    lifx,
    wiz,
    yeelight,
    dmx_usb_pro,
    encoder,
)


class Calling:
    """A buffer whose exporter calls the same light again, when it is asked and let go."""

    def __init__(self, light: Light, levels: bytes, closes: bool) -> None:
        self.light = light
        self.levels = levels
        self.closes = closes
        self.busy = False

    def again(self) -> None:
        if self.busy:
            return
        self.busy = True
        try:
            if self.closes:
                self.light.close()
            self.light.send(self.levels)
        except ORDINARY:
            pass
        self.busy = False

    def __buffer__(self, flags: int) -> memoryview:
        self.again()
        return memoryview(bytearray(self.levels))

    def __release_buffer__(self, view: memoryview) -> None:
        self.again()
        view.release()


class Liar(np.ndarray[tuple[int, ...], np.dtype[np.uint8]]):
    """An array that says it has another shape and size."""

    def __getattribute__(self, name: str, /) -> object:
        return {"size": 3, "shape": (1, 3)}.get(name) or super().__getattribute__(name)


def valid_frame(s: Source, light: Light, levels: bytes) -> Frame:
    """These levels in one of the forms that every sender takes."""
    rgb = np.frombuffer(levels, np.uint8).reshape(-1, 3)
    kind = s.below(18)
    part = 0 if light.whole_levels else s.below(4) / 4
    if kind == 0:
        return levels
    if kind == 1:
        return bytearray(levels)
    if kind == 2:
        return memoryview(bytearray(b"\x55" + levels + b"\x55"))[1:-1]
    if kind == 3:
        return rgb
    if kind in (4, 5):
        wide = np.float32 if kind == 4 else np.float64
        return rgb.astype(wide) + wide(part)
    if kind == 6:
        names = ("i2", ">u2", "<i4", ">i4", "u4", "i8", ">u8", "u8")
        return rgb.astype(names[s.below(len(names))])
    if kind == 7:
        return np.asfortranarray(rgb.astype(np.float32) + np.float32(part))
    if kind == 8:
        return rgb[::-1].copy()[::-1]
    if kind == 9:
        return np.repeat(rgb.astype(np.float64), 2, axis=0)[::2]
    if kind == 10:
        # Not aligned.
        raw = bytearray(1 + len(levels) * 8)
        raw[1:] = (rgb.astype(np.float64) + part).tobytes()
        return np.frombuffer(raw, np.float64, len(levels), 1).reshape(-1, 3)
    if kind in (11, 12):
        return (rgb.astype(np.float64) + part).astype(">f4" if kind == 11 else ">f8")
    if kind == 13:
        return rgb.astype(np.float16) + np.float16(part)
    if kind == 14:
        return rgb.astype(np.longdouble) + np.longdouble(part)
    if kind == 15:
        wide = (rgb.astype(np.float32) + np.float32(part)).reshape(-1, 3)
        wide.setflags(write=False)
        return wide
    if kind == 16:
        pages = mmap.mmap(-1, len(levels))
        pages[:] = levels
        return np.frombuffer(pages, np.uint8).reshape(-1, 3)
    # With nothing around it: a read outside is found at once.
    return np.array(rgb, order="C")


def odd_frame(s: Source, light: Light, levels: bytes) -> object:
    """What a sender may take or refuse, but has to survive."""
    rgb = np.frombuffer(levels, np.uint8).reshape(-1, 3)
    kind = s.below(24)
    size = len(levels)
    if kind == 0:
        return levels[: s.below(size)]
    if kind == 1:
        return levels + b"1"
    if kind == 2:
        formats = ("c", "b", "B", "?")
        return memoryview(levels).cast(formats[s.below(4)])
    if kind == 3:
        return memoryview(levels).cast("B", (size // 3, 3))
    if kind == 4:
        return memoryview(levels)[::-1]
    if kind == 5:
        return memoryview(levels[:1]).cast("B", ())
    if kind in (6, 7):
        return Calling(light, levels, kind == 7)
    if kind == 8:
        wild = (np.nan, np.inf, -np.inf, -1.0, 256.0, 1e300, -2147483649.0, 9.3e18)
        floats = rgb.astype(np.float64)
        floats.flat[s.below(size)] = wild[s.below(len(wild))]
        with np.errstate(over="ignore"):
            return floats.astype(("d", "f", "e", "g")[s.below(4)])
    if kind == 9:
        return rgb.astype(np.int64) * -(10 ** s.below(18))
    if kind == 10:
        return rgb.view(Liar)
    if kind == 11:
        return np.zeros(
            (size // 3, 3),
            dtype=("V3", "S0", "V0", "U1", "O", "M8[s]", "c8", "?")[s.below(8)],
        )
    if kind == 12:
        return np.zeros((size // 3, 0, 3), np.uint8)
    if kind == 13:
        return np.broadcast_to(np.float32(7), (size // 3, 3))
    if kind == 14:
        return rgb.reshape(-1)
    if kind == 15:
        return array.array("BbHfdq"[s.below(6)], [1] * size)
    if kind == 16:
        types = (
            ctypes.c_ubyte,
            ctypes.c_float,
            ctypes.c_double,
            ctypes.c_float.__ctype_be__,
        )
        return (types[s.below(4)] * size)()
    if kind == 17:
        view = memoryview(levels)
        view.release()
        return view
    if kind == 18:
        return mmap.mmap(-1, size)
    if kind == 19:
        return (None, 7, "a" * size, [1] * size, object(), np.uint8(3))[s.below(6)]
    if kind == 20:
        return np.ma.masked_array(rgb)
    if kind in (21, 22):
        # Its fields fit, but for what the fuzzer changes.
        sizes = (1, 4, 8, 0, -1, 3, size)
        item = sizes[s.below(len(sizes))]
        shape = [size // (item if item > 0 else 1)]
        if s.byte() & 1:
            shape = [
                (0, 1, -1, size // 3, 3, 1 << 62)[s.below(6)] for _ in range(s.below(5))
            ]
        strides = [(item, 1, 0, -1, 3, -(1 << 62))[s.below(6)] for _ in shape]
        suboffsets = [s.below(3) - 1 for _ in shape] if s.byte() % 4 == 0 else None
        formats = ("B", "f", "d", None, "", ">f", "<d", "@B", "ddd", "q")
        exporter = globals()["Exporter"](
            levels, s.below(8), item, formats[s.below(10)], shape, strides, suboffsets
        )
        try:
            # A memoryview hands the fields on, and is a type that senders trust more.
            return memoryview(exporter) if s.byte() & 1 else exporter
        except ORDINARY:
            return exporter
    return rgb.T


def describe(frame: Frame) -> str:
    if isinstance(frame, np.ndarray):
        return f"{frame.dtype.str} {frame.shape} {frame.strides}"
    return type(frame).__name__


def difference(ours: list[bytes], theirs: list[bytes]) -> str:
    if len(ours) != len(theirs):
        return f"{len(ours)} packets, not {len(theirs)}"
    for number, (a, b) in enumerate(zip(ours, theirs, strict=True)):
        if a != b:
            at = next((i for i, (x, y) in enumerate(zip(a, b)) if x != y), -1)
            return f"packet {number}, byte {at}: {a[at : at + 8]!r}, not {b[at : at + 8]!r}"
    return "none"


def run(data: bytes) -> None:
    s = Source(data)
    make = LIGHTS[s.below(len(LIGHTS))]
    settings = s.at
    try:
        light = make(s)
    except ValueError:
        return  # settings that don't go together
    twin: Light | None = make(Source(data, settings))
    for turn in range(1 + s.below(3)):
        levels = s.take(light.pixels * 3)
        if light.native and s.byte() % 4 == 0:
            form = odd_frame if s.byte() & 1 else valid_frame
            kind, count = s.below(8), light.pixels + s.below(4) - 1
            try:
                light.native(form(s, light, levels), kind, count)
            except ORDINARY:
                pass
            twin = None
            continue
        if s.byte() % 3 == 0:
            try:
                light.send(cast(Frame, odd_frame(s, light, levels)))
            except ORDINARY:
                pass
            twin = None  # the two may have sent something else now
            continue
        frame = valid_frame(s, light, levels)
        before = len(light.packets()) if twin and light.model else 0
        try:
            light.send(frame)
        except RuntimeError:
            assert twin is None, "a sender that is open refused a valid frame"
            continue
        if twin is None or (light.paced and turn):
            continue
        twin.send(levels)
        packets, plain = light.packets(), twin.packets()
        about = f"{make.__name__}, {light.pixels} LEDs, turn {turn}, {describe(frame)}"
        assert packets == plain, (
            f"another form, other packets: {about}: {difference(packets, plain)}"
        )
        if light.model is not None:
            packets, model = packets[before:], light.model(levels)
            assert packets == model, (
                f"not as the model: {about}: {difference(packets, model)}"
            )
    light.close()
    light.packets()


def shared_senders(stop: threading.Event) -> list[Callable[[], None]]:
    """What several threads do at once, each with one thing that it checks."""
    sender = SharedArtNetSender._test_sender(destination=HOST, mode="discard")
    numbers = iter(range(1 << 30))
    ddp_sender = DDPSender._test_sender(3000, destination=HOST, mode="discard")
    gather = encoders.RGBGather(tuple(reversed(range(1000))))
    lights = [make(Source(bytes([1, 30, 1, 1, 1, 9, 1]))) for make in LIGHTS]

    def parts() -> None:
        while not stop.is_set():
            layout = ArtNetLayout(pixel_count=5, universe=next(numbers) % 900)
            try:
                part: ArtNetPart = sender.add(layout)
            except ValueError:
                continue  # another thread has these channels
            for level in range(20):
                part.fill(bytes([level]) * 15)
                sender.send()
            part.remove()

    def gathered() -> None:
        while not stop.is_set():
            for level in (1, 200):
                frame = np.full((1000, 3), level, np.float32)
                assert gather.encode(frame) == bytes([level]) * 3000, "frames got mixed"

    def one_sender() -> None:
        while not stop.is_set():
            ddp_sender.send(np.zeros((1000, 3), np.float64))

    def every_light() -> None:
        while not stop.is_set():
            for light in lights:
                light.send(bytes(light.pixels * 3))

    return [parts, gathered, one_sender, every_light]


def threads(seconds: float, races: bool) -> None:
    """Several threads with the same senders. With races they also write into frames while
    these are sent, which callers must not do, but which must not harm the process."""
    stop = threading.Event()
    failures: list[BaseException] = []
    work = shared_senders(stop) * 2
    if races:
        gil = getattr(sys, "_is_gil_enabled", lambda: True)()
        frame = np.zeros((20000, 3), np.float64)
        buffer = bytearray(3000)
        target = DDPSender._test_sender(60000, destination=HOST, mode="discard")
        small = DDPSender._test_sender(3000, destination=HOST, mode="discard")

        def write() -> None:
            while not stop.is_set():
                if gil:
                    # Without one this may free what is being copied, which callers must not do.
                    frame.resize((40000, 3), refcheck=False)
                    frame.resize((20000, 3), refcheck=False)
                frame[:] = np.nan
                frame[:] = 1.0
                try:
                    buffer.extend(b"1" * 5000)
                    del buffer[3000:]
                except BufferError:
                    pass  # it is being sent

        def send() -> None:
            while not stop.is_set():
                for sender, data in ((target, frame), (small, buffer)):
                    try:
                        sender.send(cast(Frame, data))
                    except (ValueError, BufferError):
                        pass  # its length changed on the way

        work += [write, send, send]

    def guarded(job: Callable[[], None]) -> None:
        try:
            job()
        except BaseException as error:  # noqa: BLE001  A Rust panic is one.
            failures.append(error)
            stop.set()

    running = [threading.Thread(target=guarded, args=(job,)) for job in work]
    for thread in running:
        thread.start()
    stop.wait(seconds)
    stop.set()
    for thread in running:
        thread.join()
    if failures:
        raise failures[0]


def main(arguments: list[str]) -> None:
    what, seconds = arguments[0], float(arguments[1])
    if what in ("threads", "races"):
        threads(seconds, what == "races")
        return
    assert what == "random", "random, threads or races"
    seed = int(arguments[2]) if len(arguments) > 2 else time.time_ns()
    print(f"seed {seed}", flush=True)
    numbers, end, runs = random.Random(seed), time.monotonic() + seconds, 0
    while time.monotonic() < end:
        run(numbers.randbytes(numbers.randrange(200)))
        runs += 1
    print(f"{runs} runs", file=sys.stderr)
