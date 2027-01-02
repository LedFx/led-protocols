# Ideas for speed that we tried

These were measured and are not in the library. Each section says what came out, why it was left
out, and when it is worth another look. What the library does instead is in
[How packets go out](sending.md).

Times are in microseconds (µs). A difference of a few percent between two runs means little.

## Registered I/O on Windows

Winsock has a second way to send, [registered I/O](https://learn.microsoft.com/windows/win32/winsock/riorqueue)
(RIO). A program registers the memory of its packets once, puts requests into a queue, and reads
from another queue which of them are done.
[`RIOSend`](https://learn.microsoft.com/windows/win32/api/mswsock/nc-mswsock-lpfn_riosend) sends to one
receiver, and [`RIOSendEx`](https://learn.microsoft.com/windows/win32/api/mswsock/nc-mswsock-lpfn_riosendex)
takes an address with each packet. With the flag `RIO_MSG_DEFER` a request may wait for the next
ones, so that Windows gets many at once.

We hoped for the most from it with multicast, where each packet has an address of its own and
[segmentation](sending.md#one-send-for-many-packets) can't help.

### What came out

Four ways to send the same packets:

- **One send each**: `send`, or `sendto` with an address each. The library does this for multicast.
- **Segmentation**: one `send` with
  [`UDP_SEND_MSG_SIZE`](https://learn.microsoft.com/windows/win32/winsock/ipproto-udp-socket-options).
  The library does this for one receiver.
- **RIO**: a request for each packet.
- **RIO, deferred**: the same, with `RIO_MSG_DEFER` on all but the last.

Time until the last packet was done: the median of three runs, and the fastest and slowest run.
6 packets of 638 bytes are about 1,000 LEDs in sACN, and 59 are 10,000. 21 packets of 1,450 bytes are
10,000 LEDs in DDP.

To one address:

| Packets | One send each | Segmentation | RIO | RIO, deferred | RIO, deferred, against segmentation |
| --- | --- | --- | --- | --- | --- |
| 1 of 638 bytes | 13.5 (11.0 to 18.0) | 13.3 (10.6 to 17.8) | 13.3 (10.6 to 17.2) | 12.7 (10.6 to 17.9) | 5 % faster to 1 % slower |
| 6 of 638 bytes | 46 (44 to 50) | 36 (33 to 40) | 47 (44 to 51) | 44 (41 to 48) | 19 to 24 % slower |
| 59 of 638 bytes | 410 (329 to 470) | 270 (252 to 347) | 405 (328 to 477) | 361 (297 to 439) | 18 to 34 % slower |
| 6 of 1,450 bytes | 48 (47 to 49) | 37 (37 to 38) | 48 (48 to 50) | 45 (44 to 46) | 20 to 22 % slower |
| 21 of 1,450 bytes | 151 (133 to 155) | 98 (85 to 101) | 152 (134 to 156) | 140 (119 to 144) | 40 to 44 % slower |

An address for each packet:

| Packets | One send each | RIO | RIO, deferred | RIO, deferred, against one send each |
| --- | --- | --- | --- | --- |
| 1 of 638 bytes | 20.9 (10.2 to 21.0) | 20.0 (9.9 to 20.3) | 19.5 (9.5 to 20.1) | 4 to 7 % faster |
| 6 of 638 bytes | 51 (38 to 55) | 50 (37 to 53) | 47 (35 to 50) | 7 to 9 % faster |
| 59 of 638 bytes | 533 (461 to 605) | 498 (425 to 559) | 461 (394 to 510) | 14 to 16 % faster |
| 6 of 1,450 bytes | 50 (50 to 51) | 49 (49 to 50) | 46 (46 to 48) | 7 to 8 % faster |
| 21 of 1,450 bytes | 143 (142 to 149) | 139 (136 to 148) | 127 (126 to 137) | 8 to 11 % faster |

The last column compares the ways within each run. The times differ much more from run to run than
that, because the computer was busy with other work.

RIO doesn't send in the background here: when the calls were over, nearly all of the time was over
too. The packets were done at most 1.7 µs later.

### How it was measured

On 2 January 2027, on a Windows 11 computer (build 26300.10075) with a Ryzen 9 9900X, over
loopback. Three runs of 1,500 rounds. In each round every way sent once, and each round began with
another one. All sockets had a send buffer of 4 MiB. The sender and the thread that received the
packets each had a processor of their own.

The program is [`native/bench/registered_io/main.rs`](../native/bench/registered_io/main.rs). It was
tidied after these runs, and a short run of it since then shows the same. It uses the packet
sizes of the library, which was then at `5424a6b`, but none of its code. No build of the library
needs it. To run it on Windows (with fewer than 9 processors its two threads may share one):

```sh
cd native/bench/registered_io
rustc --edition 2024 -O main.rs -o registered_io.exe
./registered_io.exe 1500
```

### What we don't know

- How it does with a real network card. Loopback also does the work of the receiving side, in all
  four ways, and no card cuts a segmented piece there.
- How it does with real multicast. Windows refused it over loopback (error 10051), and with a TTL of
  0 (error 10022). In the second table each packet went to another loopback address instead.
- Whether [`RIO_MSG_COMMIT_ONLY`](https://learn.microsoft.com/windows/win32/api/mswsock/nc-mswsock-lpfn_riosend)
  after all requests is faster. Microsoft's page says that the last request is slow without it. We
  didn't try it.
- Whether all packets may be in one registered buffer, as they were here. The page on
  [`RIO_BUF`](https://learn.microsoft.com/windows/win32/api/mswsockdef/ns-mswsockdef-rio_buf)
  recommends one large buffer with many parts. The page on `RIOSend` says that no other part of a
  buffer may be used while a send from it is pending.

### Why it isn't in the library

To one address it is slower than what we have. With an address each it saves at most 16 %, and
only 7 to 9 % at 1,000 LEDs in sACN. For that we would have a second way to send on Windows, and
would have to keep it right:

- Sockets made for it. A normal `send` on such a socket failed (error 10038), so a sender couldn't go
  back to it as it does when segmentation is refused.
- Packets in registered memory, which has to stay where it is until Windows is done with it. Now they
  are in ordinary buffers.
- Two queues for each socket, and errors that come from a queue instead of from the call. What a
  light that refuses packets looks like there, and how `send` gives up after 200 ms, would have to be
  found out.
- More `unsafe` code, and the tests of all this on Windows.

### Look again if

- somebody sends large sACN shows over multicast from Windows, and the time in `send` is what limits
  them. Unicast is the first thing to try then.
- it can be measured over a real card, and is at least 20 % faster there for 1,000 LEDs or more.
- Windows lets one request of RIO carry many packets, or changes how it handles them.

## A compiler profile of real sends (PGO)

The compiler can build the library with a record of which code runs most
([profile-guided optimization](https://doc.rust-lang.org/rustc/profile-guided-optimization.html)).
The record came from a run through all senders, encoders and types of levels.

Whole sends of 170 LEDs of `uint8`, without a profile and with three recordings of the same program. The
loops that convert and reorder levels were left out of the record:

| | Without | 1 | 2 | 3 |
| --- | --- | --- | --- | --- |
| sACN, one frame right after another | 2.34 | 2.25 | 2.24 | 2.25 |
| sACN, 60 a second | 11.20 | 9.94 | 10.14 | 10.09 |
| DDP, one frame right after another | 2.22 | 2.17 | 2.15 | 2.16 |
| DDP, 60 a second | 10.52 | 9.69 | 9.61 | 9.31 |

So a send after a pause gets about 10 % faster. But making the packets of 10,000 LEDs for Twinkly,
with the LEDs or colors in another order, got 28, 28 and 36 % slower, although that loop was not in
the record. Art-Net with `float32` and accurate white got 12, 9 and 9 % slower, which is no more than
two builds without a profile can differ in such a row (up to 15 %). With the loops in the record
others suffered, and which ones changed with each recording.

Measured on 2 January 2027 at `5424a6b`, on a Ryzen 7 5800X with Linux 6.12 and Python 3.13, to a
virtual network card. The sends are medians of 5 processes, the loops of 4. AVX-512, ARM and the time
it would add to a release were not measured.

**Look again if** there is a way to build the loops as they are now and only the rest with a profile.

## Segmentation for a receiver on the same computer

It makes `send` faster there too: on Windows 59 packets of sACN took 247 µs instead of 428, and 295
packets 1,033 instead of 2,145. But nothing slows the packets down on their way, and they come faster
than a program reads them. What arrived of frames with 295 packets (50,000 LEDs in sACN), with the
receive buffer that the system gives by default:

| | One by one | Segmentation |
| --- | --- | --- |
| Linux, a program that only reads, sACN | 100 % arrived | 85 % |
| Linux, 10 µs of work for each packet, sACN | 73 % | 45 % |
| Linux, 10 µs of work for each packet, DDP | 51 % | 30 % |
| Windows, a program that only reads, sACN | 100 % | 98 % |
| Windows, 10 µs of work for each packet, sACN | 77 % | 56 % |
| Windows, 10 µs of work for each packet, DDP | 58 % | 35 % |

So the senders don't use it for an address of the computer itself. Measured on 1 January 2027 for
[#121](https://github.com/LedFx/led-protocols/pull/121), on a Ryzen 9 9900X with Linux 6.18 and
Windows 11.

**Look again if** receivers on the same computer commonly have large buffers, or can tell a sender
how much they take.

## One copy less of a frame

The sender copies a frame first and makes the packets from the copy. In a trial it made the packets
of `uint8` levels straight from the caller's array. 170 LEDs, medians of 8 processes:

| | With the copy | Without |
| --- | --- | --- |
| sACN, one frame right after another | 2.40 | 2.37 |
| sACN, 60 a second | 11.20 | 11.46 |
| DDP, one frame right after another | 2.28 | 2.25 |
| DDP, 60 a second | 10.76 | 10.61 |

0.03 µs is not worth a pointer into memory that another thread may change meanwhile. Measured on
2 January 2027 on the Ryzen 7 5800X, as above, while
[#127](https://github.com/LedFx/led-protocols/pull/127) was being made.

**Look again if** large frames are to get faster where the card cuts the packets: the copy is a
larger part there, and was not measured.

## No look at the clock for sACN

In 0.12 `E131Sender` asked Python for the time at each frame, to know when a frame that doesn't
change has to be sent again. To see what that cost at most, a trial gave it a fixed time instead.
170 LEDs one right after another took 2.33 instead of 2.39 µs, the median of 16 processes. At 60 a
second the difference was lost between the runs. Measured like the trial before, and with its change
in both.

Since 0.13 the sender reads the clock in Rust, once for a frame. In the same change a `send` of 170
LEDs went from about 3,430 to 3,260 instructions, and its time changed by less than two runs differ.
Measured on 2 January 2027 on a Ryzen 9 9900X with Linux 6.18, over loopback. The sender needs the
time, so there is nothing left to save.

**Look again if** the clock is read more than once for a frame.

## Our own copy and system call on Alpine

Alpine's C library, musl, copies memory more slowly than glibc: that takes about 1,200 more instructions
for a packet of 1,440 bytes. Its `sendmmsg` is a loop, with 21 system calls instead of 1 for 10,000 LEDs
in DDP. How many more instructions one `send` takes:

| | DDP, 170 LEDs | sACN, 170 | DDP, 10,000 | sACN, 10,000 |
| --- | --- | --- | --- | --- |
| Outside the kernel | 14 % | 9 % | 251 % | 117 % |
| With the kernel | 4 % | 3 % | 20 % | 10 % |

A copy and a system call of our own could take most of that away. For small frames it is little, so
we left both as they are. Measured on 2 January 2027 at `a787a2f`, on a Ryzen 9 9900X with Linux 6.18
and Python 3.14, over loopback, with musl 1.2.6 and glibc 2.41.

**Look again if** somebody sends 10,000 LEDs or more from Alpine, and the time in `send` is what limits
them.

## Packets at the start of a cache line

On an AMD Zen 3 processor the kernel sometimes needs longer to copy a packet, and where the packet lies
in our memory has a part in it. The library doesn't choose that place. It could.

What was found, with `socket.send` of finished packets of 528, 638 and 1,450 bytes:

- The copy is slow if two things come together. The packet starts at bytes 13 to 43 of a cache line of
  64, and it starts at nearly the same place in its page of 4 KiB as the kernel's buffer.
- A slow copy adds about 0.15 µs to a send of 1.96 µs with 528 bytes, and 0.35 µs with 1,450. The time is in
  the kernel's `_copy_from_iter`: its part grew from 3 to 15 %. Linux copies there with
  [one `rep movsb`](https://github.com/torvalds/linux/blob/v6.12/arch/x86/include/asm/uaccess_64.h).
- The kernel's buffer was at one of four places in the page for 528 and 638 bytes, and at one of two for
  1,450. We found no way to tell which one comes next. It often stays the same for many sends.
- Bytes 13 to 43 were slow with all three sizes. Packets at the start of a line were not, at 32 or 64
  places in the page and with 7 buffers one after the other. But there is one exception that we can't
  explain: in 1 of 6 processes with 1,450 bytes, bytes 0 to 11 were slow too.

So for single packets the start of a line would probably avoid the slow copy most of the time, without
knowing the kernel's buffer. This was not tried with the library. Now our packets lie where the allocator puts them. glibc gives multiples of 16 bytes, and two of the
four such places in a line, 16 and 32, are within 13 to 43.

To switch it on and off, let a second UDP socket of the same computer get a packet of the same size,
and don't read it. The kernel then often takes another buffer for the next sends. Or move the packet by a few bytes.

Measured on 2 January 2027 on a Ryzen 7 5800X with Linux 6.12.124 in a virtual machine, with Linux's dummy
network card, one send right after another.

**What would have to be measured first:**

- The exception above, in many more processes.
- Many packets in one piece. The kernel copies them one behind the other, so each has another place in
  a line there. One fixed place of ours may then help only some of them.
- Our own senders, at 60 frames a second. There a send takes more than 10 µs, and it may not show. One right
  after another, frames of 50,000 LEDs did have two speeds, but the kernel's copy had only 9 to 18 % of the
  difference. Most of it was in the copies that the library makes itself.
- Other processors, above all a Raspberry Pi, and other sizes and kernels.

**Look again if** this shows a gain for more than single packets.
