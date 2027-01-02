# Errors

| Error | Meaning |
| --- | --- |
| `ValueError`, `TypeError` | The sender doesn't take the frame or a setting. Nothing was sent. |
| `ConnectionRefusedError` | Nothing listens on the port of the light. It may need a setting first, as [WLED does for Art-Net](protocols/artnet.md#wled). |
| other `OSError` | The system could not send. `errno` says why, for example `EHOSTUNREACH` or `ENETUNREACH`. |
| `OSError` without `errno` | The system took no more packets for 200 ms, and the frame did not go out. |
| `socket.gaierror` | The host name is unknown. Raised when the sender is made. |
| `RuntimeError` | The sender is closed, or it is for Hue or Yeelight and `connect()` was not called yet. |
| `TimeoutError` | The light did not answer `connect()` in time. Only Hue and Yeelight. |

`ConnectionRefusedError`, `TimeoutError` and `socket.gaierror` are `OSError`s too.
`HueSender` has more, because its session can end: see [its page](protocols/hue.md#errors).

Errors of the system keep their number, also "invalid argument" (`EINVAL`, on Windows
`WSAEINVAL`, when the computer has lost the address that the socket sends from).

## A light that is gone

These protocols send over UDP, which has no answer. So a `send` that succeeds doesn't prove
that the light is there.

A sender for one receiver connects its socket, and the system then tells it of a receiver
that is gone. It often learns that only from a datagram that is already out, and the next
`send` raises the error. For the same reason the first `send` after the light is back can
still raise. The frame of a `send` that raises was not sent, or not completely.

Multicast and broadcast have no one receiver, so nothing reports that one is gone.

**Linux.** An absent host is reported every few seconds, each time ARP gives up on it, and
the sends in between succeed. Treat one `EHOSTUNREACH` as the host being gone, and don't
take the next success as its return. A host that goes away while frames are sent to it
takes longer to be reported the first time. Linux trusts the address that it has cached for up to 45
seconds, waits 5 more and asks three times, so it can take about 50 seconds with the default settings
([arp(7)](https://man7.org/linux/man-pages/man7/arp.7.html)). Only
an ICMP "destination unreachable" counts as a receiver that is gone. An expired TTL, or a
datagram that needs fragmenting, fails nothing.

**Windows.** The system reports a closed port as `WSAECONNRESET`, and on a receive, not on
a send. The senders receive what is waiting before they send, and raise it as
`ConnectionRefusedError` too. So does `connect()` of Hue.

How macOS and Windows report an absent host has not been measured.
