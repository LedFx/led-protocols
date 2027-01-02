"""Independent wire fixtures for session-owned vendor transports."""

import base64
import functools
import itertools
import json
import struct
from collections.abc import Callable
from typing import cast

import numpy as np
import pytest
from colors import ORDERS, captured, expected, frame_of
from numpy.typing import DTypeLike, NDArray

from led_protocols import Frame, NanoleafSender
from led_protocols import encoders as vendor
from led_protocols._sender import ColorOrder


@pytest.mark.parametrize(
    ("order", "payload"),
    [
        ("RGB", b"\x11\x22\x33"),
        ("RBG", b"\x11\x33\x22"),
        ("GRB", b"\x22\x11\x33"),
        ("GBR", b"\x22\x33\x11"),
        ("BRG", b"\x33\x11\x22"),
        ("BGR", b"\x33\x22\x11"),
    ],
)
def test_adalight_one_pixel_receiver_count(order: ColorOrder, payload: bytes) -> None:
    assert (
        vendor.encode_adalight(
            np.array([[17, 34, 51]], dtype=np.uint8), color_order=order
        )
        == b"Ada\0\0\x55" + payload
    )


def test_adalight_back_to_back_stream_receiver() -> None:
    # Adafruit b9d88f8a LEDstream.pde lines 183-189: count is inclusive.
    frames = [
        np.array([[1, 2, 3]], dtype=np.uint8),
        np.array([[4, 5, 6], [7, 8, 9]], dtype=np.uint8),
    ]
    stream = b"".join(vendor.encode_adalight(f, color_order="RGB") for f in frames)
    pending = bytearray()
    delivered = []
    for byte in stream:
        pending.append(byte)
        if len(pending) >= 6:
            assert pending[:3] == b"Ada"
            high, low, checksum = pending[3:6]
            assert checksum == high ^ low ^ 0x55
            wanted = 6 + 3 * (256 * high + low + 1)
            if len(pending) == wanted:
                delivered.append(bytes(pending[6:]))
                pending.clear()
    assert delivered == [b"\1\2\3", b"\4\5\6\7\10\11"]
    assert not pending


@pytest.mark.parametrize("order", ["RGB", "GBR"])
def test_awa_is_adalight_with_check_bytes(order: ColorOrder) -> None:
    for dtype in (np.uint8, np.int16, np.float32, np.float64, np.longdouble, ">f4"):
        frame = np.arange(-300, 300).astype(dtype).reshape(-1, 3)[::-2]
        packet = vendor.encode_awa(frame, color_order=order)
        assert packet[:3] == b"Awa"
        assert packet[3:-3] == vendor.encode_adalight(frame, color_order=order)[3:]


@pytest.mark.parametrize(
    "bad",
    [
        b"",
        b"1234",
        np.zeros((2, 4)),
        np.zeros(3),
        np.zeros((2, 3), dtype=complex),
        np.array([[0, np.nan, 0]]),
        np.array([[0, np.nan, 0]], dtype=np.float32),
        np.array([[0, np.nan, 0]], dtype=np.float16),
        memoryview(b"123456")[::2],
        [[1, 2, 3]],
    ],
    ids=str,
)
def test_awa_refuses_the_frames_that_adalight_refuses(bad: object) -> None:
    errors = []
    for encode in (vendor.encode_adalight, vendor.encode_awa):
        with pytest.raises((TypeError, ValueError)) as caught:
            encode(cast(Frame, bad))
        errors.append((caught.type, str(caught.value)))
    assert errors[0] == errors[1]


def test_awa_refuses_settings_that_no_board_takes() -> None:
    led, calibration = bytes(3), vendor.AwaCalibration(255, 160, 160, 160)
    makers: tuple[Callable[..., object], ...] = (
        functools.partial(vendor.encode_adalight, led),
        functools.partial(vendor.encode_awa, led),
        functools.partial(vendor.RGBGather, (0,)),
    )
    for make, order in itertools.product(makers, ("", "rgb", "RGBW")):
        with pytest.raises(ValueError, match="color_order must be one of 'RGB', "):
            make(color_order=order)
    for white in ("None", "White", "Zero"):
        with pytest.raises(ValueError, match="white_mode must be one of 'zero', "):
            vendor.encode_awa(led, white_mode=white)  # type: ignore[arg-type]
    for frame in (led, bytes(5), np.zeros((1, 3)), np.zeros((4097, 4))):
        with pytest.raises(ValueError):
            vendor.encode_awa(frame, white_mode="given")
    with pytest.raises(ValueError, match="white that the receiver makes"):
        vendor.encode_awa(led, white_mode="zero", calibration=calibration)
    with pytest.raises(ValueError, match="gain must be between 0 and 255"):
        vendor.AwaCalibration(256, 0, 0, 0)
    with pytest.raises(TypeError, match="blue must be an integer"):
        vendor.AwaCalibration(0, 0, 0, cast(int, 1.5))


def test_the_defaults_are_those_of_the_senders() -> None:
    led = bytes([1, 2, 3])
    area = "12345678-1234-1234-1234-123456789abc"
    assert vendor.encode_adalight(led) == vendor.encode_adalight(led, color_order="RGB")
    assert vendor.encode_awa(led) == vendor.encode_awa(
        led, color_order="RGB", white_mode=None, calibration=None
    )
    assert vendor.encode_govee(led) == vendor.encode_govee(led, stretch=True)
    assert vendor.encode_hue(led, (7,), entertainment_id=area) == vendor.encode_hue(
        led, (7,), entertainment_id=area, sequence=0
    )
    nanoleaf = vendor.encode_nanoleaf_anim_data
    assert nanoleaf(led, (7,)) == nanoleaf(led, (7,), version=2)


def test_a_call_from_before_0_13_is_refused() -> None:
    led = bytes(3)
    area = "12345678-1234-1234-1234-123456789abc"
    adalight: Callable[..., bytes] = vendor.encode_adalight
    govee: Callable[..., bytes] = vendor.encode_govee
    hue: Callable[..., bytes] = vendor.encode_hue
    nanoleaf: Callable[..., str] = vendor.encode_nanoleaf_anim_data
    for call in (
        lambda: adalight(led, "RGB"),
        lambda: govee(led, True),
        lambda: hue(led, area, (7,), 0),
        lambda: nanoleaf(led, 2, (7,)),
    ):
        with pytest.raises(TypeError, match="positional argument"):
            call()


def test_openrgb_literal_v3_packet() -> None:
    got = vendor.encode_openrgb(
        np.array([[17, 34, 51], [68, 85, 102]], dtype=np.uint8), 0x12345678
    )
    assert got == bytes.fromhex(
        "4f524742785634121a0400000e0000000e00000002001122330044556600"
    )


def test_hue_literal_ascii_uuid_and_duplicate_components() -> None:
    got = vendor.encode_hue(
        np.array([[-0.9, 34.9, 255.9]]),
        (7,),
        entertainment_id="12345678-1234-1234-1234-123456789abc",
        sequence=254,
    )
    assert (
        got
        == b"HueStream\2\0\xfe\0\0\0\0"
        + b"12345678-1234-1234-1234-123456789abc"
        + b"\7\0\0\x22\x22\xff\xff"
    )


@pytest.mark.parametrize("stretch", [False, True])
def test_govee_independent_envelope_checksum(stretch: bool) -> None:
    packet = vendor.encode_govee(
        np.array([[17, 34, 51]], dtype=np.uint8), stretch=stretch
    )
    body = json.loads(packet)
    raw = base64.b64decode(body["msg"]["data"]["pt"])
    assert raw[:6] == bytes([187, 0, 5, 176, int(stretch), 1])
    assert raw[6:9] == b"\x11\x22\x33"
    assert raw[-1] == (15 if not stretch else 14)
    assert packet == json.dumps(body).encode()


@pytest.mark.parametrize("segments", [1, 4, 10, 84, 85, 255])
def test_govee_writes_the_length_of_what_follows_the_command(segments: int) -> None:
    packet = vendor.encode_govee(np.zeros((segments, 3), dtype=np.uint8), stretch=False)
    raw = base64.b64decode(json.loads(packet)["msg"]["data"]["pt"])
    after_the_command = raw[4:-1]
    assert int.from_bytes(raw[1:3], "big") == len(after_the_command)
    assert len(after_the_command) == 2 + 3 * segments


@pytest.mark.parametrize(
    "dtype",
    [
        np.uint8,
        np.float32,
        np.float64,
        np.int64,
        np.uint64,
        np.float16,
        np.longdouble,
        ">f8",
        ">i4",
        np.bool_,
    ],
)
def test_strided_rgb_is_ordered_and_owned(dtype: DTypeLike) -> None:
    original = np.array([[1, 2, 3], [4, 5, 6], [7, 8, 9]], dtype=dtype)
    frame = original[::-2, ::-1]
    expected = frame.astype(np.uint8).tobytes()
    packet = vendor.encode_adalight(frame, color_order="RGB")
    original[:] = 0
    assert packet[6:] == expected
    assert isinstance(packet, bytes)


@pytest.mark.parametrize(
    "name,limit",
    [("adalight", 65536), ("awa", 4096), ("openrgb", 65535), ("govee", 255)],
)
def test_vendor_count_limits(name: str, limit: int) -> None:
    encode = getattr(vendor, "encode_" + name)
    device = [0] if name == "openrgb" else []
    packet = encode(np.zeros((limit, 3), dtype=np.uint8), *device)
    assert isinstance(packet, bytes)
    for count in (0, limit + 1):
        with pytest.raises(ValueError):
            encode(np.zeros((count, 3), dtype=np.uint8), *device)


@pytest.mark.parametrize(
    "frame",
    [
        np.zeros(3),
        np.zeros((3, 1)),
        np.zeros((1, 3), dtype=complex),
        np.array([[object(), 1, 2]], dtype=object),
        memoryview(np.zeros(3, dtype=np.int8)),
    ],
)
def test_rejects_non_rgb_and_unsupported_formats(frame: Frame) -> None:
    with pytest.raises((ValueError, TypeError)):
        vendor.encode_adalight(frame, color_order="RGB")


def test_openrgb_count_and_lengths_decode_independently() -> None:
    packet = vendor.encode_openrgb(bytes(3 * 257), 23)
    assert struct.unpack_from("<III", packet, 4) == (23, 1050, 1034)
    assert struct.unpack_from("<IH", packet, 16) == (1034, 257)


@pytest.mark.parametrize(
    "dtype", ["uint8", "float32", "float64", "int64", "longdouble"]
)
def test_cached_rgb_gather_preserves_order(dtype: str) -> None:
    gather = vendor.RGBGather((2, 0, 1))
    frame = np.array([[1, 2, 3], [4, 5, 6], [7, 8, 9]], dtype=dtype)
    output = gather.encode(frame)
    frame[:] = 0
    assert output == b"\7\10\11\1\2\3\4\5\6"
    with pytest.raises(ValueError):
        gather.encode(np.zeros((2, 3)))


@pytest.mark.parametrize("order", ORDERS)
def test_rgb_gather_orders_the_colors_too(order: ColorOrder) -> None:
    indices = tuple(reversed(range(200)))
    gather = vendor.RGBGather(indices, color_order=order)
    for dtype in ("uint8", "float32", "float64", "int16"):
        frame = frame_of(200, dtype)
        assert gather.encode(frame) == expected(frame[::-1], order, "None")


@pytest.mark.parametrize("permutation", [(), (0, 0), (0, 2), (-1, 0), (True,)])
def test_rgb_gather_rejects_malformed_permutations(
    permutation: tuple[int, ...],
) -> None:
    with pytest.raises((TypeError, ValueError)):
        vendor.RGBGather(permutation)


def panels_of(anim_data: str) -> list[tuple[int, list[tuple[int, ...]]]]:
    """Each panel's ID and its frames of R, G, B, W and T, read as section 3.2.6.1 has it.

    https://nanoleaf.atlassian.net/wiki/spaces/nlapid/pages/2789310530 (version 8):
    the number of panels, and for each one its ID, its number of frames and those.
    """
    numbers = map(int, anim_data.split(" "))
    panels = []
    for _ in range(next(numbers)):
        panel_id, frames = next(numbers), next(numbers)
        panels.append(
            (panel_id, [tuple(itertools.islice(numbers, 5)) for _ in range(frames)])
        )
    assert not list(numbers)
    return panels


def test_the_example_of_nanoleafs_document() -> None:
    text = "3 82 1 255 0 255 0 20 60 1 0 255 255 0 20 118 1 0 0 0 0 20"
    assert panels_of(text) == [
        (82, [(255, 0, 255, 0, 20)]),
        (60, [(0, 255, 255, 0, 20)]),
        (118, [(0, 0, 0, 0, 20)]),
    ]


def test_nanoleaf_anim_data_literal() -> None:
    frame = np.array([[17, 34, 51], [68, 85, 102]], dtype=np.uint8)
    expected = "2 7 1 17 34 51 0 0 9 1 68 85 102 0 0"
    assert vendor.encode_nanoleaf_anim_data(frame, (7, 9), version=1) == expected
    assert (
        vendor.encode_nanoleaf_anim_data(frame.tobytes(), (7, 9), version=2) == expected
    )


_rng = np.random.default_rng(20261218)


@pytest.mark.parametrize(
    ("version", "panel_ids", "frame"),
    [
        (1, (7, 9), np.array([[17, 34, 51], [68, 85, 102]], dtype=np.uint8)),
        (
            1,
            (255, 0, 3),
            np.array(
                [[-0.9, 0.5, 255.9], [256.0, -300.7, 12.0], [1.99, 2.01, 254.999]]
            ),
        ),
        (
            2,
            (65535, 1, 300),
            np.array([[-1.5, 127.5, 300.25], [0, 1, 2], [255, 254, 253]], np.float32),
        ),
        (2, (9, 8, 7), np.array([[-5, 300, 128], [0, 255, 256], [1, 2, 3]])),
        (2, (4, 2), np.array([[-7, 900, 31], [255, 0, 12]], dtype=np.int16)),
        (1, tuple(range(255)), _rng.uniform(-50, 300, (255, 3))),
        (2, tuple(range(8188)), _rng.uniform(-1e6, 1e6, (8188, 3))),
        (2, tuple(range(65535, 65535 - 500, -1)), _rng.uniform(-9, 270, (500, 3))),
    ],
)
def test_nanoleaf_anim_data_has_one_frame_for_each_panel(
    version: int, panel_ids: tuple[int, ...], frame: NDArray[np.number]
) -> None:
    got = vendor.encode_nanoleaf_anim_data(frame, panel_ids, version=version)
    assert isinstance(got, str)
    levels = [[int(level) for level in led] for led in np.clip(frame, 0, 255)]
    assert panels_of(got) == [
        (panel_id, [(*led, 0, 0)])
        for panel_id, led in zip(panel_ids, levels, strict=True)
    ]


def nanoleaf_udp_rgb(frame: NDArray[np.number], panel_ids: tuple[int, ...]) -> bytes:
    """The RGB bytes NanoleafSender puts in its version-2 datagram."""
    sender = captured(lambda: NanoleafSender("127.0.0.1", panel_ids))
    try:
        sender.send(frame)
        packet = sender._engine.captures()[0][0]
    finally:
        sender.close()
    return b"".join(packet[4 + 8 * i : 7 + 8 * i] for i in range(len(panel_ids)))


@pytest.mark.parametrize(
    "frame",
    [
        np.array([[1e300, -1e300, 255.9], [2.0**63, -(2.0**63), 0.99]]),
        np.array([[3e38, -3e38, 256.0], [-0.99, 1e10, 255.5]], dtype=np.float32),
        np.array([[60000, -60000, 255.9], [256, -1, 1.5]], dtype=np.float16),
        np.array([[2**64 - 1, 2**63, 255], [256, 0, 1]], dtype=np.uint64),
        np.array([[2**63 - 1, -(2**63), 300], [-1, 0, 255]], dtype=np.int64),
        np.array(
            [
                [np.finfo(np.longdouble).max, np.finfo(np.longdouble).min, 255.9],
                [256, -1, 1.5],
            ],
            dtype=np.longdouble,
        ),
    ],
)
def test_nanoleaf_anim_data_clamps_then_truncates_like_the_udp_sender(
    frame: NDArray[np.number],
) -> None:
    panel_ids = (11, 12)
    rgb = nanoleaf_udp_rgb(frame, panel_ids)
    (r1, g1, b1), (r2, g2, b2) = rgb[:3], rgb[3:]
    expected = f"2 11 1 {r1} {g1} {b1} 0 0 12 1 {r2} {g2} {b2} 0 0"
    assert vendor.encode_nanoleaf_anim_data(frame, panel_ids, version=2) == expected


def test_nanoleaf_anim_data_huge_levels_clamp_rather_than_zero() -> None:
    frame = np.array([[1e300, -1e300, 255.9], [2.0**63, 1e19, 0.99]])
    assert (
        vendor.encode_nanoleaf_anim_data(frame, (1, 2), version=2)
        == "2 1 1 255 0 255 0 0 2 1 255 255 0 0 0"
    )
    unsigned = np.array([[2**64 - 1, 0, 256]], dtype=np.uint64)
    assert (
        vendor.encode_nanoleaf_anim_data(unsigned, (5,), version=1)
        == "1 5 1 255 0 255 0 0"
    )


@pytest.mark.parametrize(
    ("version", "panel_ids"),
    [
        (1, (256,)),
        (1, (-1,)),
        (1, tuple(range(256))),
        (2, (65536,)),
        (2, tuple(range(8189))),
        (2, (1, 1)),
        (1, (3, 4, 3)),
        (2, (True,)),
        (2, [1, 2]),
        (0, (1,)),
        (3, (1,)),
    ],
)
def test_nanoleaf_anim_data_rejects_bad_layouts(
    version: int, panel_ids: tuple[int, ...]
) -> None:
    frame = np.zeros((len(panel_ids), 3), dtype=np.uint8)
    with pytest.raises((ValueError, TypeError)):
        vendor.encode_nanoleaf_anim_data(frame, panel_ids, version=version)


@pytest.mark.parametrize(
    "frame",
    [
        np.zeros((1, 3)),
        np.zeros((3, 3)),
        np.zeros((2, 4)),
        np.zeros(6),
        bytes(5),
        bytes(9),
    ],
)
def test_nanoleaf_anim_data_rejects_frames_not_matching_the_layout(
    frame: Frame,
) -> None:
    with pytest.raises(ValueError):
        vendor.encode_nanoleaf_anim_data(frame, (1, 2), version=2)


@pytest.mark.parametrize("frame", [np.zeros((0, 3)), b""])
def test_nanoleaf_anim_data_rejects_an_empty_layout(frame: Frame) -> None:
    # NanoleafSender refuses an empty layout too; LedFx never flushes one.
    with pytest.raises(ValueError):
        vendor.encode_nanoleaf_anim_data(frame, (), version=2)
