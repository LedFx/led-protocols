# How packets go out

A frame of many LEDs is many packets. The senders make all of them first and then give them to
the system at once. `send` waits until it has taken them, for 200 ms at most. That time begins
when the system takes no more, and then counts for the whole frame. `service()` does the same.

If your program stands still in the middle of a frame, because the computer is busy or sleeps, the
rest goes out afterwards, however long that was. Also when the 200 ms are over, the sender tries the
rest once more, and raises only if the system refuses that too.

After the sleep of a laptop a repeat of [a picture that stands
still](senders.md#a-picture-that-stands-still) goes out once, not as often as was missed. On Windows
[the clock that the senders use](https://doc.rust-lang.org/std/time/struct.Instant.html#underlying-system-calls)
[counts the sleep](https://learn.microsoft.com/windows/win32/api/profileapi/nf-profileapi-queryperformancecounter),
so the repeat is due at once. On [Linux](https://man7.org/linux/man-pages/man2/clock_gettime.2.html)
and macOS it doesn't, so the repeat comes after what was left of its interval.
`service(now=True)` doesn't wait for that.

## One send for many packets

Most of the time of a large frame is the system's, which handles each packet by itself. So on Linux
and Windows a sender gives it the packets of one size together, up to 64 in one piece. Linux has
that since 4.18 (`UDP_SEGMENT`), and Windows since 10 version 2004 (`UDP_SEND_MSG_SIZE`). The
network card cuts the piece into the packets, or the system does if the card can't. The light gets
the same packets in the same order.

This is done for a sender to one address. It isn't

- for multicast, the usual way of sACN: each universe goes to a group of its own, and a piece
  has only one address. With many universes an `E131Sender` for one receiver is much faster.
- for a broadcast.
- for a receiver on the same computer. It would get the packets faster than it can read them.

If the system refuses, for example because the packets are larger than the network's MTU, the
sender gives it each packet by itself, for that frame and all later ones. macOS has nothing
like it for programs.

`ethtool -k eth0 | grep tx-udp-segmentation` says whether a card cuts the pieces itself. If it
does, a capture made on the sending computer (Wireshark, tcpdump) shows the piece as one large
packet. Capture at the light or at a switch to see the real ones.

[Ideas for speed that we tried](speed-ideas.md) has what is not in the library, and why.

## Lights that are off

Linux keeps some packets for a light that it looks for in the network, and drops the oldest for
each new one. `send` doesn't wait meanwhile, and [says so](errors.md) once Linux gives up. For
that the senders ask for a send buffer of 208 KiB where the system's default is smaller.

## Lights with little memory

A light can't get packets faster than its own link carries them. At 100 Mbit/s the 59 packets of
10,000 LEDs in sACN take 3.2 ms, together or one by one.

A program in a container or a virtual machine on the sending computer has no such link, and its
address is not one of the computer's own. If it loses packets of frames with more than 80 or so,
give it a larger receive buffer (`SO_RCVBUF`, and `net.core.rmem_max` on Linux).
