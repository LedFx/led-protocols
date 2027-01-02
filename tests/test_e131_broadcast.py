"""E1.31 to a broadcast address, which the OS refuses without SO_BROADCAST."""

from ipaddress import IPv4Address, IPv6Address

import pytest
from colors import captured
from network_namespace import run_in_network_namespace

from led_protocols import E131Sender
from led_protocols._sender import Host


def test_every_receiver_on_the_network_gets_the_frame_and_its_sync() -> None:
    result = run_in_network_namespace(
        """
from led_protocols import E131Sender

receivers = []
for _ in range(2):
    receiver = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    receiver.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    receiver.bind(("", 5568))
    receiver.settimeout(2)
    receivers.append(receiver)
sender = E131Sender(
    "127.255.255.255", 1, universe_size=1, broadcast=True, sync_universe=63999
)
sender.send(bytes([1, 2, 3]))
# Discovery still goes to its group, which this host has no route to.
sender.service()
sender.send(bytes([4, 5, 6]))
sizes = [[len(r.recv(2048)) for _ in range(8)] for r in receivers]
print(json.dumps({"sizes": sizes, "cleanup": sender._engine.close(False)}))
"""
    )
    # Three universes and their sync, twice.
    assert result == {"sizes": [[638, 638, 638, 49] * 2] * 2, "cleanup": None}


def test_only_a_broadcast_sender_may_broadcast() -> None:
    broadcast = E131Sender("127.255.255.255", 1, broadcast=True)
    unicast = E131Sender("127.0.0.1", 1)
    multicast = E131Sender.multicast(1)
    assert broadcast._engine._test_broadcast()
    assert not unicast._engine._test_broadcast()
    assert not multicast._engine._test_broadcast()


def test_data_and_sync_go_to_the_address_and_discovery_to_its_group() -> None:
    sender = captured(
        lambda: E131Sender(
            "192.0.2.255",
            1,
            universe_size=2,
            port=6000,
            broadcast=True,
            sync_universe=63999,
        )
    )
    sender.send(bytes(3))
    sender.service()
    assert [destination for _, destination in sender._engine.captures()] == [
        "192.0.2.255:6000",
        "192.0.2.255:6000",
        "192.0.2.255:6000",
        "239.255.250.214:5568",
    ]


@pytest.mark.parametrize(
    "destination", ["239.255.0.1", IPv4Address("239.255.0.1"), IPv6Address("::1")]
)
def test_broadcast_refuses_what_is_not_an_ipv4_broadcast(destination: Host) -> None:
    with pytest.raises(ValueError):
        E131Sender(destination, 1, broadcast=True)
