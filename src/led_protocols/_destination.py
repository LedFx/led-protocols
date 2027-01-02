"""Destinations shared by the UDP senders."""

import socket
from ipaddress import IPv4Address, IPv6Address, ip_address
from typing import TypeAlias

# What a native UDP engine takes: "address:port", or an address object and
# port that the engine converts itself. Those engines raise ValueError for IPv6.
SocketDestination: TypeAlias = str | tuple[IPv4Address | IPv6Address, int]


def address_of(host: str | IPv4Address | IPv6Address) -> IPv4Address | IPv6Address:
    """Look up a name. An address of a class stays as it is."""
    if not isinstance(host, (str, IPv4Address, IPv6Address)):
        raise TypeError(f"host must be a str or IPv4Address, not {type(host).__name__}")
    if host == "":
        raise ValueError("host is empty")
    if isinstance(host, str):
        return a_light(ip_address(socket.gethostbyname(host)))
    return a_light(host)


def a_light(address: IPv4Address | IPv6Address) -> IPv4Address | IPv6Address:
    """Refuse 0.0.0.0, which the system takes for this computer. "" means it too."""
    if address.is_unspecified:
        raise ValueError(f"host {address} is not the address of a light")
    return address


def socket_destination(
    destination: str | IPv4Address | IPv6Address, port: int
) -> SocketDestination:
    return (address_of(destination), port)
