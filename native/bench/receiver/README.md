# The recorder

`ledfx-receiver` records the datagrams that reach a port of 127.0.0.1, with the time at which
each arrived. It knows no protocol, changes nothing and answers nothing. What a light makes of
the packets is for the simulated lights in [`tests/reference/`](../../../tests/reference/README.md)
to say, which can take a recording after the run.

```sh
cargo build --locked --release --bin ledfx-receiver
target/release/ledfx-receiver 5568 batched recording.pcapng
```

| Argument | Meaning |
| --- | --- |
| Port | The port to listen on. With `0` the system chooses a free one. |
| `batched` or `portable` | `batched` takes up to 64 datagrams at once on Linux (`recvmmsg`), and is the same as `portable` elsewhere. `portable` takes them one by one. |
| File | Where the recording goes. Without it the program only counts. |

It writes a line of JSON when it is ready: the port, the size of the socket's buffer, the way it
receives (`backend`) and whose clock the times are from (`clock`). Write anything to its standard
input to stop it, or close it. It stops 20 ms after the last datagram, or after 200 ms, writes the file, and
then a second line: the packets, their bytes, and how many the system dropped because the
socket's buffer was full (`null` where the system doesn't say, which is everywhere but on Linux).

## The times

With `batched` on Linux they are the kernel's, from when it took the datagram from the network
(`SO_TIMESTAMPNS`). Otherwise they are from when the program read it, which is later and less
regular (`program`). The file says which, in the description of its interface.

## The file

[pcapng](https://www.ietf.org/archive/id/draft-ietf-opsawg-pcapng-03.html), which Wireshark and
tcpdump open. The headers of IPv4 and UDP are made up from the addresses, and only these are
true in them. The number of dropped packets is in the statistics at the end.

The recording is in memory until the end, so a long one of many LEDs needs a lot: 50,000 LEDs at
60 frames a second are 9 MB each second.

It doesn't sleep while it waits for packets, and so takes one core. Give it one that the sender
doesn't use. What it counts is what loopback and this computer did. It is no measure of a network
or a light.

`python bench/receiver/test_receiver.py` tests the program that was built. In WSL with mirrored
networking the computer's own loopback loses packets before they reach a socket. Run both in a
network namespace there: `unshare -rn sh -c 'ip link set lo up; python ...'`.
