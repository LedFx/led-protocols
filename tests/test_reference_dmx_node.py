"""What an LED node shows that waits for ArtSync and for the sync of E1.31."""

import zlib
from pathlib import Path

import pytest
from colors import DTYPES, ORDERS, WHITE_MODES, WHITES, expected, frame_of, sent
from reference.dmx_node.simulator import ArtNetNode, SacnNode

from led_protocols import ArtNetSender, E131Sender, SharedArtNetSender, SharedE131Sender
from led_protocols._sender import ColorOrder
from led_protocols.artnet import ArtNetLayout
from led_protocols.e131 import E131Destinations, E131Layout

RECORDED = Path(__file__).parent / "reference" / "dmx_node"


def recorded(protocol: str) -> list[tuple[str, int, bytes]]:
    """The commands that record.py gave to the original node."""
    data = (RECORDED / f"{protocol}.bin").read_bytes()
    commands: list[tuple[str, int, bytes]] = []
    at = 0
    while at < len(data):
        if data[at : at + 1] == b"W":
            commands.append(
                ("wait", int.from_bytes(data[at + 1 : at + 5], "little"), b"")
            )
            at += 5
        else:
            end = at + 4 + int.from_bytes(data[at + 2 : at + 4], "little")
            commands.append(("packet", data[at + 1], data[at + 4 : end]))
            at = end
    return commands


@pytest.mark.parametrize("protocol", ["art_net", "sacn"])
def test_the_simulator_shows_what_the_original_node_showed(protocol: str) -> None:
    node = ArtNetNode(4 * 170) if protocol == "art_net" else SacnNode(4 * 170)
    answers = (RECORDED / f"{protocol}.txt").read_text(encoding="ascii").splitlines()
    for number, ((command, value, data), answer) in enumerate(
        zip(recorded(protocol), answers, strict=True)
    ):
        if command == "wait":
            node.wait(value / 1000)
        else:
            node.receive_from(value, data)
        node.wait(0)
        shown = zlib.crc32(b"".join(node.slots))
        assert f"{shown:08x}" == answer, (
            f"command {number}: {command} {value} {data[:140]!r}"
        )


def levels_of(node: ArtNetNode | SacnNode) -> bytes:
    return b"".join(bytes(led) for led in node.leds)


def art_net(
    pixels: int, order: ColorOrder = "RGB", white: str = "None", sync: bool = True
) -> ArtNetSender:
    return ArtNetSender._test_sender(
        destination="127.0.0.1",
        port=6454,
        universe=1,
        universe_size=510 if white == "None" else 512,
        even_packet_size=True,
        start_channel=1,
        pixel_count=pixels,
        pixels_per_device=0,
        pre_amble=b"",
        post_amble=b"",
        color_order=order,
        white_mode=WHITE_MODES[white],
        broadcast=False,
        sync=sync,
        mode="capture",
    )


def sacn(
    pixels: int,
    order: ColorOrder = "RGB",
    white: str = "None",
    sync_universe: int | None = 63999,
) -> E131Sender:
    return E131Sender._test_sender(
        E131Layout(
            pixels,
            universe_size=510 if white == "None" else 512,
            color_order=order,
            white_mode=WHITE_MODES[white],
        ),
        E131Destinations.unicast("127.0.0.1"),
        source_name="test",
        mode="capture",
        sync_universe=sync_universe,
        clock=lambda: 0.0,
    )


@pytest.mark.parametrize("sync", [False, True])
@pytest.mark.parametrize("dtype", DTYPES)
@pytest.mark.parametrize("pixels", [1, 128, 171, 600])
def test_art_net_lights_every_led(pixels: int, dtype: str, sync: bool) -> None:
    for order in ORDERS:
        for white in WHITES:
            node = ArtNetNode(pixels, channels=3 if white == "None" else 4)
            sender = art_net(pixels, order, white, sync)
            for number in range(3):
                frame = frame_of(pixels, dtype, number)
                before = len(sent(sender))
                sender.send(frame)
                for packet in sent(sender)[before:]:
                    node.receive(packet)
                assert levels_of(node) == expected(frame, order, white)
            assert not node.refused


@pytest.mark.parametrize("dtype", DTYPES)
@pytest.mark.parametrize("pixels", [1, 128, 171, 600])
def test_e131_lights_every_led(pixels: int, dtype: str) -> None:
    for order in ORDERS:
        for white in WHITES:
            node = SacnNode(pixels, channels=3 if white == "None" else 4)
            sender = sacn(pixels, order, white)
            for number in range(3):
                frame = frame_of(pixels, dtype, number)
                before = len(sent(sender))
                sender.send(frame)
                for packet in sent(sender)[before:]:
                    node.receive(packet)
                assert levels_of(node) == expected(frame, order, white)
            assert not node.refused


def test_the_universes_of_art_net_change_together() -> None:
    node, sender = ArtNetNode(600), art_net(600)
    first, second = frame_of(600, "uint8"), frame_of(600, "uint8", 9)
    sender.send(first)
    sender.send(second)
    *packets, sync = sent(sender)
    for packet in packets:
        node.receive(packet)
        # The first frame shows at once, since no ArtSync came before it.
    assert levels_of(node) == first.tobytes()
    node.receive(sync)
    assert levels_of(node) == second.tobytes()


def test_the_universes_of_e131_change_together() -> None:
    node, sender = SacnNode(600), sacn(600, sync_universe=7962)
    first, second = frame_of(600, "uint8"), frame_of(600, "uint8", 9)
    sender.send(first)
    sender.send(second)
    packets = sent(sender)
    for data, before, after in (
        (packets[:5], bytes(1800), first.tobytes()),
        (packets[5:], first.tobytes(), second.tobytes()),
    ):
        *levels, sync = data
        for packet in levels:
            node.receive(packet)
            assert levels_of(node) == before
        node.receive(sync)
        assert levels_of(node) == after


def test_a_node_that_is_told_not_to_wait_never_waits() -> None:
    """Why no packet of a stream with sync packets sets Force_Synchronization, bit 5 of
    the options.

    With it the node wouldn't freeze when the sync packets stop. But it doesn't wait
    for them either, so the universes change one by one.
    """
    node, sender = SacnNode(600), sacn(600, sync_universe=7962)
    first, second = frame_of(600, "uint8"), frame_of(600, "uint8", 9)
    sender.send(first)
    sender.send(second)
    packets = sent(sender)
    assert all(packet[112] == 0 for packet in packets[:4] + packets[5:9])
    shown = bytes(1800)
    for frame, start in ((first, 0), (second, 5)):
        for number, packet in enumerate(packets[start : start + 4]):
            node.receive(packet[:112] + b"\x20" + packet[113:])
            size = min(1800, 510 * (number + 1))
            shown = frame.tobytes()[:size] + shown[size:]
            assert levels_of(node) == shown
        node.receive(packets[start + 4])
        assert levels_of(node) == frame.tobytes()


def test_a_node_that_waited_shows_a_stream_without_sync() -> None:
    """Why every packet of a stream without sync packets sets Force_Synchronization: the
    node goes on waiting for those of an earlier stream otherwise."""
    node, synchronized, sender = SacnNode(600), sacn(600), sacn(600, sync_universe=None)
    synchronized.send(frame_of(600, "uint8"))
    synchronized.close()
    for packet in sent(synchronized):
        node.receive(packet)
    shown = []
    for number in range(30):
        frame = frame_of(600, "uint8", number + 1)
        sender.send(frame)
        for packet in sent(sender)[-4:]:
            node.receive(packet)
        shown.append(levels_of(node) == frame.tobytes())
        node.wait(0.1)
    # 2.5 s after the last sync packet
    assert shown == [False] * 25 + [True] * 5


def test_no_frame_of_e131_is_out_of_sequence() -> None:
    node, sender = SacnNode(200), sacn(200)
    for number in range(600):
        sender.send(frame_of(200, "uint8", number))
        for packet in sent(sender)[-3:]:
            node.receive(packet)
        assert levels_of(node) == frame_of(200, "uint8", number).tobytes()
    assert not node.refused


def test_a_still_picture_of_e131_keeps_the_source_alive() -> None:
    node, sender = SacnNode(200), sacn(200)
    frame, handed_over = frame_of(200, "uint8"), 0
    sender.send(frame)
    for tenth in range(300):
        sender.service(tenth / 10)
        packets = sent(sender)[handed_over:]
        handed_over += len(packets)
        for packet in packets:
            node.receive(packet)
        node.wait(0.1)
        assert node.has_source
    assert levels_of(node) == frame.tobytes()
    assert set(node.refused) <= {"an extended packet that isn't a sync"}


@pytest.mark.parametrize("protocol", ["art_net", "sacn"])
def test_a_closed_sender_leaves_the_light_dark(protocol: str) -> None:
    node = ArtNetNode(600) if protocol == "art_net" else SacnNode(600)
    sender = art_net(600) if protocol == "art_net" else sacn(600)
    sender.send(frame_of(600, "uint8"))
    sender.close()
    for packet in sent(sender):
        node.receive(packet)
    assert levels_of(node) == bytes(1800)
    assert not isinstance(node, SacnNode) or not node.has_source


def test_lights_that_share_universes_of_art_net() -> None:
    node = ArtNetNode(400)
    sender = SharedArtNetSender._test_sender(
        destination="127.0.0.1", sync=True, mode="capture"
    )
    left = sender.add(ArtNetLayout(pixel_count=100, universe=1))
    right = sender.add(ArtNetLayout(pixel_count=300, universe=1, start_channel=301))
    picture = frame_of(400, "uint8")
    left.fill(picture[:100])
    right.fill(picture[100:])
    sender.send()
    for packet in sent(sender):
        node.receive(packet)
    assert levels_of(node) == picture.tobytes()
    before = len(sent(sender))
    left.remove()
    for packet in sent(sender)[before:]:
        node.receive(packet)
    assert levels_of(node) == bytes(300) + picture[100:].tobytes()


def test_lights_that_share_universes_of_e131() -> None:
    node = SacnNode(400)
    sender = SharedE131Sender._test_sender(
        E131Destinations.unicast("127.0.0.1"), source_name="test", mode="capture"
    )
    left = sender.add(E131Layout(100))
    right = sender.add(E131Layout(300, start_channel=301))
    picture = frame_of(400, "uint8")
    left.fill(picture[:100])
    right.fill(picture[100:])
    sender.send()
    for packet in sent(sender):
        node.receive(packet)
    assert levels_of(node) == picture.tobytes()
    before = len(sent(sender))
    left.remove()
    for packet in sent(sender)[before:]:
        node.receive(packet)
    assert levels_of(node) == bytes(300) + picture[100:].tobytes()
