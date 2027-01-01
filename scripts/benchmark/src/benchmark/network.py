"""A network of its own for everything that sends.

Some of the libraries send to multicast groups without being asked. In a network
namespace with no real card no packet can leave the computer, and the ports of the
protocols are free. It has the loopback and two dummy cards, which count what they are
given and throw it away.
"""

import os
import socket
import subprocess
from pathlib import Path
from typing import NamedTuple

# How large a socket's receive buffer may be. A small one loses packets that a faster
# receiver would have had. A namespace doesn't show it, so this is read before.
_LIMIT = Path("/proc/sys/net/core/rmem_max")
RECEIVE_BUFFER = int(_LIMIT.read_text()) if _LIMIT.exists() else 0
# What a socket gets that asks for nothing. Sending waits when this one is full.
_DEFAULT = Path("/proc/sys/net/core/wmem_default")
SEND_BUFFER = int(_DEFAULT.read_text()) if _DEFAULT.exists() else 0
ENOUGH = 4 << 20

LOOPBACK = "127.0.0.1"


class Card(NamedTuple):
    name: str
    address: str
    receiver: str


# On loopback the sender also does the work of the receiving side. On a dummy card it
# does what it does for a real one. Real ones differ in one thing: whether the card cuts
# a large piece of data into packets (UDP segmentation offload) or leaves it to Linux.
CARDS = {
    "offload": Card("d0", "192.0.2.1", "192.0.2.9"),
    "plain": Card("d1", "198.51.100.1", "198.51.100.9"),
}


def isolate() -> None:
    """Move this process, and all that it starts from here on, into such a namespace."""
    uid, gid = os.getuid(), os.getgid()
    try:
        os.unshare(os.CLONE_NEWUSER | os.CLONE_NEWNET)
        Path("/proc/self/uid_map").write_text(f"0 {uid} 1")
        Path("/proc/self/setgroups").write_text("deny")
        Path("/proc/self/gid_map").write_text(f"0 {gid} 1")
        _run("ip link set lo up")
        # The C client of openpixelcontrol drops a frame when its send buffer is full, and a
        # new connection has a small one. TCP alone uses this.
        for buffer in ("tcp_wmem", "tcp_rmem"):
            sizes = f"4096 {4 * ENOUGH} {4 * ENOUGH}"
            Path(f"/proc/sys/net/ipv4/{buffer}").write_text(sizes)
        # A card with IPv6 would send packets of its own.
        Path("/proc/sys/net/ipv6/conf/default/disable_ipv6").write_text("1")
        for card in CARDS.values():
            _run(f"ip link add {card.name} type dummy")
            _run(f"ip address add {card.address}/24 dev {card.name}")
            _run(f"ip link set {card.name} up")
            lladdr = "lladdr 02:00:00:00:00:09"
            _run(f"ip neighbour add {card.receiver} {lladdr} dev {card.name}")
        _run("ethtool -K d0 tx-udp-segmentation on")
        _run("ethtool -K d1 tx-udp-segmentation off")
        # So that multicast has somewhere to go, and no library gets an error for it.
        _run("ip route add 224.0.0.0/4 dev d0")
    except (OSError, subprocess.CalledProcessError) as error:
        raise SystemExit(
            f"No network namespace: {error}. CONTRIBUTING.md says how to allow it."
        ) from error
    check()


def _run(command: str) -> None:
    subprocess.run(command.split(), check=True)


def given() -> int:
    """How many packets the two cards have been given."""
    lines = Path("/proc/self/net/dev").read_text().splitlines()[2:]
    counters = {
        name.strip(): rest.split() for name, rest in (x.split(":") for x in lines)
    }
    return sum(int(counters[card.name][9]) for card in CARDS.values())


def check() -> None:
    """Refuse to go on where a packet could leave."""
    interfaces = {name for _, name in socket.if_nameindex()}
    if interfaces != {"lo", *(card.name for card in CARDS.values())}:
        raise SystemExit(f"Not in a network of its own: {interfaces}")


# What tc's netem does to each packet on its way. A delay of 5 ms with a jitter of 5 ms is
# anything from 0 to 10 ms for each packet by itself, and so changes their order.
BAD = {
    "none": (),
    "1 % loss": ("loss", "1%"),
    "0 to 10 ms delay": ("delay", "5ms", "5ms"),
}


def worsen(name: str, seed: int) -> None:
    """Make the loopback of this namespace a bad network, or a good one again."""
    check()
    subprocess.run(
        ["tc", "qdisc", "del", "dev", "lo", "root"], check=False, capture_output=True
    )
    if BAD[name]:
        subprocess.run(
            [
                *("tc", "qdisc", "add", "dev", "lo", "root", "netem"),
                *("limit", "100000", *BAD[name], "seed", str(seed)),
            ],
            check=True,
        )
