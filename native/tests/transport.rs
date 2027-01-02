use super::*;
use crate::output::Output;
use std::cell::Cell;
use std::collections::VecDeque;
use std::time::Duration;

fn a_second() -> Deadline {
    Deadline::at(Instant::now() + Duration::from_secs(1))
}
#[test]
fn accepted_prefixes_and_no_duplicate_retry() {
    for prefix in 0..=4 {
        let mut steps = VecDeque::from([Ok(prefix), Err(io::Error::other("failed"))]);
        let mut offsets = vec![];
        let now = Instant::now();
        let result = drive_batch(
            4,
            64,
            now + Duration::from_secs(1),
            || now,
            |offset, _| {
                offsets.push(offset);
                steps.pop_front().unwrap()
            },
            |_| Ok(()),
        );
        if prefix == 0 {
            assert!(result.is_err());
        } else {
            assert_eq!(result.unwrap(), prefix);
        }
        assert_eq!(
            offsets,
            if prefix == 0 || prefix == 4 {
                vec![0]
            } else {
                vec![0, prefix]
            }
        );
    }
}
#[test]
fn unreachable_receiver_is_reported_after_progress() {
    for kind in [
        io::ErrorKind::ConnectionRefused,
        io::ErrorKind::HostUnreachable,
        io::ErrorKind::NetworkUnreachable,
    ] {
        let mut steps = VecDeque::from([Ok(1), Err(io::Error::from(kind))]);
        let now = Instant::now();
        let result = drive_batch(
            4,
            64,
            now + Duration::from_secs(1),
            || now,
            |_, _| steps.pop_front().unwrap(),
            |_| Ok(()),
        );
        assert_eq!(result.unwrap_err().kind(), kind);
    }
}
#[test]
fn interrupted_would_block_and_readiness_deadline() {
    let now = Instant::now();
    let time = Cell::new(now);
    let waits = Cell::new(0);
    let mut steps = VecDeque::from([
        Err(io::Error::from(io::ErrorKind::Interrupted)),
        Err(io::Error::from(io::ErrorKind::WouldBlock)),
        Ok(1),
    ]);
    assert_eq!(
        drive_batch(
            1,
            64,
            now + Duration::from_secs(1),
            || time.get(),
            |_, _| steps.pop_front().unwrap(),
            |deadline| {
                waits.set(waits.get() + 1);
                assert_eq!(deadline, now + Duration::from_secs(1));
                Ok(())
            }
        )
        .unwrap(),
        1
    );
    assert_eq!(waits.get(), 1);
    let result = drive_batch(
        1,
        64,
        now + Duration::from_secs(1),
        || time.get(),
        |_, _| Err(io::Error::from(io::ErrorKind::WouldBlock)),
        |_| {
            time.set(now + Duration::from_secs(1));
            Ok(())
        },
    );
    assert_eq!(result.unwrap_err().kind(), io::ErrorKind::TimedOut);
}
#[test]
fn what_goes_out_at_once_reads_no_clock() {
    let deadline = &mut Deadline::of_frame();
    let read = || panic!("nothing was waited for");
    let sent = drive_batch_from(0, 3, 1, deadline, read, |_, _| Ok(1), |_| Ok(()));
    assert_eq!(sent.unwrap(), 3);
}
#[test]
fn a_program_that_stands_still_while_the_os_refuses_tries_again() {
    // It stands still before, in or after the wait for the OS: for 300 ms, or for hours of sleep
    // on a system whose clock counts them.
    for stop in [Duration::from_millis(300), Duration::from_hours(9)] {
        for stops_at in ["before the wait", "in the wait", "after the wait"] {
            for has_room in [true, false] {
                let time = Cell::new(Instant::now());
                let stand_still = |at| {
                    if at == stops_at {
                        time.set(time.get() + stop);
                    }
                };
                let mut tries = 0;
                let result = drive_batch_from(
                    0,
                    2,
                    1,
                    &mut Deadline::of_frame(),
                    || time.get(),
                    |_, _| {
                        tries += 1;
                        if tries > 1 && has_room {
                            return Ok(1);
                        }
                        if tries == 1 {
                            stand_still("before the wait");
                        }
                        Err(io::ErrorKind::WouldBlock.into())
                    },
                    |end| {
                        // As the real one: it ends with the time, and then says so.
                        if stops_at == "before the wait" {
                            time.set(end.max(time.get()));
                        }
                        stand_still("in the wait");
                        if time.get() >= end {
                            return Err(io::ErrorKind::TimedOut.into());
                        }
                        stand_still("after the wait");
                        Ok(())
                    },
                );
                if has_room {
                    assert_eq!(result.unwrap(), 2, "{stops_at}");
                } else {
                    assert_eq!(result.unwrap_err().kind(), io::ErrorKind::TimedOut);
                    assert_eq!(tries, 2, "{stops_at}");
                }
            }
        }
    }
}
#[test]
fn a_call_that_is_late_ends_with_the_next_refusal() {
    // All batches of a call share its time, and here it is over before the first.
    let start = Instant::now();
    let mut deadline = Deadline::of_frame();
    deadline.end(|| start);
    for room in [3, 1, 0] {
        let mut left = room;
        let result = drive_batch_from(
            0,
            3,
            1,
            &mut deadline,
            || start + Duration::from_secs(1),
            |_, _| {
                if left == 0 {
                    return Err(io::ErrorKind::WouldBlock.into());
                }
                left -= 1;
                Ok(1)
            },
            |_| panic!("there is no time left to wait"),
        );
        assert_eq!(result.ok(), (room > 0).then_some(room));
    }
}
#[test]
fn the_time_of_a_frame_begins_when_the_os_takes_no_more() {
    for refusal in [io::ErrorKind::WouldBlock, io::ErrorKind::Interrupted] {
        let start = Instant::now();
        let time = Cell::new(start);
        let mut deadline = Deadline::of_frame();
        let result = drive_batch_from(
            0,
            3,
            1,
            &mut deadline,
            || time.get(),
            |offset, _| {
                // Each takes 150 ms. The third is refused, again and again.
                time.set(time.get() + Duration::from_millis(150));
                if offset < 2 {
                    Ok(1)
                } else {
                    Err(refusal.into())
                }
            },
            |end| {
                assert_eq!(end, start + Duration::from_millis(3 * 150 + 200));
                Ok(())
            },
        );
        assert_eq!(result.unwrap(), 2);
        // One more after the end.
        assert_eq!(time.get(), start + Duration::from_millis(6 * 150));
        // What is left of the frame has no time of its own.
        let end = start + Duration::from_millis(3 * 150 + 200);
        assert_eq!(deadline.end(|| time.get()), end);
        assert!(deadline.is_over(|| time.get()));
    }
}
#[test]
fn impossible_short_udp_write_is_rejected() {
    assert_eq!(
        complete_datagram(2, 3).unwrap_err().kind(),
        io::ErrorKind::WriteZero
    );
    assert_eq!(complete_datagram(3, 3).unwrap(), 1);
}

#[test]
fn real_socket_backends_preserve_batch_payloads() {
    for (batched, connected) in [(false, false), (false, true), (true, false), (true, true)] {
        let receiver = UdpSocket::bind("127.0.0.1:0").unwrap();
        // This test drains only after the full burst. Account for kernel skb
        // overhead as well as payload bytes by requesting additional headroom.
        socket2::SockRef::from(&receiver)
            .set_recv_buffer_size(1024 * 1024)
            .unwrap();
        receiver
            .set_read_timeout(Some(Duration::from_secs(2)))
            .unwrap();
        let destination = match receiver.local_addr().unwrap() {
            std::net::SocketAddr::V4(a) => a,
            _ => unreachable!(),
        };
        let payloads: Vec<_> = (0..130u8).map(|i| vec![i; 20]).collect();
        let packets: Vec<_> = payloads
            .iter()
            .map(|p| Datagram {
                bytes: p,
                destination,
            })
            .collect();
        let destinations = if connected {
            Destinations::Receiver(destination)
        } else {
            Destinations::Groups
        };
        let mut transport = SocketTransport::new(destinations, batched, 64).unwrap();
        let allocations = crate::buffer::test_allocation_count();
        assert_eq!(
            transport.send_batch(&packets, &mut a_second()).unwrap(),
            130
        );
        assert_eq!(crate::buffer::test_allocation_count(), allocations);
        assert_eq!(
            transport.syscalls.get(),
            if batched && cfg!(target_os = "linux") {
                3
            } else {
                130
            }
        );
        assert_eq!(transport.readiness_waits.get(), 0);
        for i in 0..130u8 {
            let mut bytes = [0; 32];
            let n = receiver.recv(&mut bytes).unwrap();
            assert_eq!(&bytes[..n], &[i; 20]);
        }
        transport.close();
        assert!(transport.send_batch(&packets, &mut a_second()).is_err());
    }
}

#[test]
fn interrupted_readiness_retries_until_success_or_absolute_deadline() {
    let start = Instant::now();
    let ready = Cell::new(false);
    let waits = Cell::new(0);
    let accepted = drive_batch(
        1,
        64,
        start + Duration::from_secs(1),
        || start,
        |_, _| {
            if ready.get() {
                Ok(1)
            } else {
                Err(io::ErrorKind::WouldBlock.into())
            }
        },
        |deadline| {
            assert_eq!(deadline, start + Duration::from_secs(1));
            waits.set(waits.get() + 1);
            if waits.get() == 1 {
                Err(io::ErrorKind::Interrupted.into())
            } else {
                ready.set(true);
                Ok(())
            }
        },
    )
    .unwrap();
    assert_eq!(accepted, 1);
    assert_eq!(waits.get(), 2);
    for prefix in [0, 1] {
        let time = Cell::new(start);
        let waits = Cell::new(0);
        let mut progress = false;
        let result = drive_batch(
            2,
            64,
            start + Duration::from_secs(1),
            || time.get(),
            |offset, _| {
                assert_eq!(offset, if progress { prefix } else { 0 });
                if prefix > 0 && !progress {
                    progress = true;
                    Ok(prefix)
                } else {
                    Err(io::ErrorKind::WouldBlock.into())
                }
            },
            |deadline| {
                assert_eq!(deadline, start + Duration::from_secs(1));
                waits.set(waits.get() + 1);
                time.set(time.get() + Duration::from_millis(400));
                Err(io::ErrorKind::Interrupted.into())
            },
        );
        assert_eq!(waits.get(), 3);
        if prefix == 0 {
            assert_eq!(result.unwrap_err().kind(), io::ErrorKind::TimedOut);
        } else {
            assert_eq!(result.unwrap(), prefix);
        }
    }
}

fn ipv4(address: std::net::SocketAddr) -> SocketAddrV4 {
    match address {
        std::net::SocketAddr::V4(address) => address,
        std::net::SocketAddr::V6(_) => unreachable!(),
    }
}

/// Sends until the OS reports the closed port: the ICMP port-unreachable that
/// answers one send is reported by a later one.
fn refused(transport: &mut SocketTransport, packets: &[Datagram<'_>]) -> io::Error {
    for _ in 0..200 {
        match transport.send_batch(packets, &mut a_second()) {
            Ok(_) => std::thread::sleep(Duration::from_millis(10)),
            Err(error) => return error,
        }
    }
    panic!("a closed receiver was never reported");
}

#[test]
fn closed_receiver_is_refused_and_a_receiver_bound_again_receives() {
    for batched in [false, true] {
        let receiver = UdpSocket::bind("127.0.0.1:0").unwrap();
        let destination = ipv4(receiver.local_addr().unwrap());
        let mut transport =
            SocketTransport::new(Destinations::Receiver(destination), batched, 64).unwrap();
        let frame: Vec<_> = (0..3u8)
            .map(|i| Datagram {
                bytes: &[1, 2, 3][..=i as usize],
                destination,
            })
            .collect();
        assert_eq!(transport.send_batch(&frame, &mut a_second()).unwrap(), 3);
        drop(receiver);

        let error = refused(&mut transport, &frame);
        assert_eq!(error.kind(), io::ErrorKind::ConnectionRefused, "{error}");
        #[cfg(unix)]
        assert_eq!(error.raw_os_error(), Some(libc::ECONNREFUSED));

        // The report does not stick: a receiver bound again on the same port
        // receives the next send.
        let receiver = UdpSocket::bind(destination).unwrap();
        receiver
            .set_read_timeout(Some(Duration::from_secs(2)))
            .unwrap();
        assert_eq!(transport.send_batch(&frame, &mut a_second()).unwrap(), 3);
        for expected in [&[1][..], &[1, 2], &[1, 2, 3]] {
            let mut bytes = [0; 8];
            let n = receiver.recv(&mut bytes).unwrap();
            assert_eq!(&bytes[..n], expected);
        }
    }
}

fn receiver_output(receiver: SocketAddrV4) -> Output<SocketTransport> {
    let destinations = Destinations::Receiver(receiver);
    Output::new(
        SocketTransport::new(destinations, true, 4).unwrap(),
        receiver,
    )
}

#[test]
fn a_wait_ends_when_the_socket_has_room_and_never_after_the_deadline() {
    let transport = SocketTransport::new(Destinations::Groups, true, 1).unwrap();
    let socket = transport.groups.as_ref().unwrap();
    let start = Instant::now();
    let deadline = start + Duration::from_secs(5);
    transport.wait(socket, deadline).unwrap();
    assert!(Instant::now() < deadline);
    let error = transport.wait(socket, start).unwrap_err();
    assert_eq!(error.kind(), io::ErrorKind::TimedOut);
}

/// Reads until there are `count` datagrams, or a report.
fn answers(transport: &mut SocketTransport, count: usize) -> io::Result<Vec<Vec<u8>>> {
    let mut read = Vec::new();
    for _ in 0..200 {
        transport.receive(&mut |datagram| read.push(datagram.to_vec()))?;
        if read.len() >= count {
            break;
        }
        std::thread::sleep(Duration::from_millis(10));
    }
    Ok(read)
}

#[test]
fn one_read_takes_every_answer_that_is_waiting() {
    let receiver = UdpSocket::bind("127.0.0.1:0").unwrap();
    let destination = ipv4(receiver.local_addr().unwrap());
    let mut output = receiver_output(destination);
    output.send_frame(&[[1]]).unwrap();
    let (_, sender) = receiver.recv_from(&mut [0; 8]).unwrap();
    for number in 0..5 {
        receiver.send_to(&[number], sender).unwrap();
    }
    std::thread::sleep(Duration::from_millis(50));
    let mut read = Vec::new();
    output
        .transport
        .receive(&mut |datagram| read.push(datagram.to_vec()))
        .unwrap();
    assert_eq!(read, [[0], [1], [2], [3], [4]]);
}

#[test]
#[cfg(target_os = "linux")]
fn a_read_raises_the_report_that_the_last_batch_kept_once() {
    let receiver = UdpSocket::bind("127.0.0.1:0").unwrap();
    let destination = ipv4(receiver.local_addr().unwrap());
    let mut transport = SocketTransport::new(Destinations::Receiver(destination), true, 4).unwrap();
    let kept = io::Error::from_raw_os_error(libc::EHOSTUNREACH);
    let socket = transport.receiver.as_ref().unwrap();
    socket.reported.set(Some(kept));
    let error = transport.receive(&mut |_| {}).unwrap_err();
    assert_eq!(error.raw_os_error(), Some(libc::EHOSTUNREACH));
    transport.receive(&mut |_| {}).unwrap();
}

#[test]
fn a_sender_that_reads_answers_gets_them_and_the_report_of_a_closed_port() {
    let receiver = UdpSocket::bind("127.0.0.1:0").unwrap();
    let destination = ipv4(receiver.local_addr().unwrap());
    let mut output = receiver_output(destination);
    // Nothing is read from a socket that has not connected: anybody may write to it.
    assert!(answers(&mut output.transport, 0).unwrap().is_empty());

    let frame = [[1], [2]];
    output.send_frame(&frame).unwrap();
    let (_, sender) = receiver.recv_from(&mut [0; 8]).unwrap();
    receiver.send_to(b"first", sender).unwrap();
    receiver.send_to(b"second", sender).unwrap();
    // A send in between takes none of them.
    output.send_frame(&frame).unwrap();
    assert_eq!(
        answers(&mut output.transport, 2).unwrap(),
        [b"first".to_vec(), b"second".to_vec()]
    );

    drop(receiver);
    output.send_frame(&frame).unwrap();
    let error = answers(&mut output.transport, 1).unwrap_err();
    assert_eq!(error.kind(), io::ErrorKind::ConnectionRefused, "{error}");

    // The report does not stick.
    let receiver = UdpSocket::bind(destination).unwrap();
    receiver
        .set_read_timeout(Some(Duration::from_secs(2)))
        .unwrap();
    assert!(answers(&mut output.transport, 0).unwrap().is_empty());
    output.send_frame(&frame).unwrap();
    assert_eq!(receiver.recv(&mut [0; 8]).unwrap(), 1);
}

#[test]
fn groups_socket_never_reports_a_closed_port() {
    for batched in [false, true] {
        let receiver = UdpSocket::bind("127.0.0.1:0").unwrap();
        let destination = ipv4(receiver.local_addr().unwrap());
        drop(receiver);
        let mut transport = SocketTransport::new(Destinations::Groups, batched, 64).unwrap();
        let packet = [Datagram {
            bytes: b"frame",
            destination,
        }];
        for _ in 0..20 {
            assert_eq!(transport.send_batch(&packet, &mut a_second()).unwrap(), 1);
            std::thread::sleep(Duration::from_millis(5));
        }
    }
}

/// The option also lets in errors and queues them, so only the one socket whose
/// reports are read has it.
#[cfg(target_os = "linux")]
#[test]
fn only_the_receiver_socket_asks_for_extended_errors() {
    use std::os::fd::AsRawFd;
    let extended_errors = |socket: &UdpSocket| {
        let mut value: libc::c_int = -1;
        let mut length = std::mem::size_of_val(&value) as libc::socklen_t;
        // SAFETY: value and length are live and describe each other.
        let result = unsafe {
            libc::getsockopt(
                socket.as_raw_fd(),
                libc::IPPROTO_IP,
                libc::IP_RECVERR,
                (&raw mut value).cast(),
                &mut length,
            )
        };
        assert_eq!(result, 0);
        value
    };
    let receiver = "127.0.0.1:5568".parse().unwrap();
    let both = SocketTransport::new(Destinations::ReceiverAndGroups(receiver), true, 64).unwrap();
    assert_eq!(extended_errors(&both.receiver.unwrap().socket), 1);
    assert_eq!(extended_errors(&both.groups.unwrap()), 0);
    let groups = SocketTransport::new(Destinations::Groups, true, 64).unwrap();
    assert_eq!(extended_errors(&groups.groups.unwrap()), 0);
}

/// Datagrams of these sizes. Each has content of its own, so none can stand for another.
fn datagrams(sizes: &[usize]) -> Vec<Vec<u8>> {
    let content = |number: usize, size| (0..size).map(move |i| (number * 7 + i) as u8).collect();
    sizes
        .iter()
        .enumerate()
        .map(|(number, &size)| content(number, size))
        .collect()
}

fn to(destination: SocketAddrV4, payloads: &[Vec<u8>]) -> Vec<Datagram<'_>> {
    payloads
        .iter()
        .map(|bytes| Datagram { bytes, destination })
        .collect()
}

/// Sizes of the datagrams in a batch, around what one send with segmentation can carry.
fn batches() -> Vec<Vec<usize>> {
    vec![
        vec![638],
        vec![638; 2],
        vec![638; 63],
        vec![638; 64],
        vec![638; 65],
        vec![638; 130],
        [vec![1450; 20], vec![70]].concat(),
        [vec![1450; 64], vec![1]].concat(),
        // 45 of them are all that fit in 65,507 bytes.
        vec![1450; 45],
        vec![1450; 46],
        vec![1450; 100],
        vec![100, 200, 200, 50, 50, 300, 20, 30, 30],
        vec![400, 0, 400, 400, 0, 0, 400],
        vec![1; 70],
        (1..=70).collect(),
        (1..=70).rev().collect(),
    ]
}

#[cfg(any(target_os = "linux", windows))]
#[test]
fn a_send_joins_datagrams_of_one_size_and_address() {
    let here: SocketAddrV4 = "192.0.2.1:1".parse().unwrap();
    let there: SocketAddrV4 = "192.0.2.2:1".parse().unwrap();
    for (sizes, expected) in [
        (vec![638], 1),
        (vec![638; 64], 64),
        (vec![638; 65], 64),
        (vec![1450, 1450, 9, 9], 3),
        (vec![9, 1450], 1),
        (vec![1450; 46], 45),
        // Exactly 65,507 bytes, and one more.
        ([vec![1450; 45], vec![257]].concat(), 46),
        ([vec![1450; 45], vec![258]].concat(), 45),
        (vec![9, 0, 9], 1),
        (vec![0, 0], 1),
    ] {
        assert_eq!(joined(&to(here, &datagrams(&sizes))), expected, "{sizes:?}");
    }
    let payloads = datagrams(&[638; 3]);
    let mut packets = to(here, &payloads);
    packets[2].destination = there;
    assert_eq!(joined(&packets), 2);
}

#[cfg(all(target_os = "linux", miri))]
thread_local! {
    /// What the kernel would have been given: where to, and the datagrams of each message.
    static GIVEN: std::cell::RefCell<Vec<(Option<SocketAddrV4>, Vec<Vec<u8>>)>> =
        const { std::cell::RefCell::new(Vec::new()) };
}

/// Follows every pointer that the kernel follows, for Miri, and takes all.
#[cfg(all(target_os = "linux", miri))]
pub(super) unsafe fn sendmmsg(
    _: libc::c_int,
    headers: *mut libc::mmsghdr,
    count: libc::c_uint,
    _: libc::c_int,
) -> libc::c_int {
    // SAFETY: the caller says that so many headers are there.
    for header in unsafe { std::slice::from_raw_parts_mut(headers, count as usize) } {
        let message = &header.msg_hdr;
        // SAFETY: the caller says so of what a header points to.
        let (to, parts, size) = unsafe {
            let address = message.msg_name.cast::<libc::sockaddr_in>().as_ref();
            let parts = std::slice::from_raw_parts(message.msg_iov, message.msg_iovlen as usize);
            let bytes = |part: &libc::iovec| {
                std::slice::from_raw_parts(part.iov_base.cast::<u8>(), part.iov_len).to_vec()
            };
            let control = libc::CMSG_FIRSTHDR(message);
            let size = (!control.is_null()).then(|| *libc::CMSG_DATA(control).cast::<u16>());
            (address, parts.iter().map(bytes).collect::<Vec<_>>(), size)
        };
        assert_eq!(size.is_some(), parts.len() > 1);
        assert!(size.is_none_or(|size| usize::from(size) == parts[0].len()));
        header.msg_len = parts.iter().map(Vec::len).sum::<usize>() as _;
        let to = to.map(|to| {
            let address = Ipv4Addr::from(to.sin_addr.s_addr.to_ne_bytes());
            SocketAddrV4::new(address, u16::from_be(to.sin_port))
        });
        GIVEN.with_borrow_mut(|given| given.push((to, parts)));
    }
    count as _
}

/// For Miri: `cargo +nightly miri test --lib the_kernel_can_follow`, with
/// MIRIFLAGS=-Zmiri-disable-isolation for the sockets. They send nothing.
#[cfg(all(target_os = "linux", miri))]
#[test]
fn the_kernel_can_follow_every_pointer_of_a_batch() {
    let here: SocketAddrV4 = "127.0.0.1:1".parse().unwrap();
    let there: SocketAddrV4 = "127.0.0.2:2".parse().unwrap();
    let socket = || UdpSocket::bind("127.0.0.1:0").unwrap();
    // Miri doesn't know all options that the constructors set.
    let receiver = ReceiverSocket {
        socket: socket(),
        address: here,
        connected: Cell::new(true),
        segmentation: Cell::new(true),
        spares_this_computer: Cell::new(false),
        reported: Cell::new(None),
        unexplained: Cell::new(0),
    };
    let transport = SocketTransport {
        receiver: Some(receiver),
        groups: Some(socket()),
        batched: true,
        batch_size: 9,
        opened: Cell::new(false),
        syscalls: Cell::new(0),
        readiness_waits: Cell::new(0),
        let_go: None,
        storage: std::cell::RefCell::new(BatchStorage::new(9)),
    };
    let payloads = datagrams(&[5, 6, 6, 2, 0, 7, 7, 7, 9]);
    let mut packets = to(there, &payloads);
    packets[3].destination = here;
    // Each alone, with its address, and then those of one size together.
    let groups = Route::Groups(transport.groups.as_ref().unwrap());
    assert_eq!(transport.linux_batch(groups, &packets).unwrap(), 9);
    let alone = packets
        .iter()
        .map(|p| (Some(p.destination), vec![p.bytes.to_vec()]));
    assert_eq!(GIVEN.take(), alone.collect::<Vec<_>>());

    let packets = to(here, &payloads);
    let receiver = Route::Receiver(transport.receiver.as_ref().unwrap());
    assert_eq!(transport.linux_batch(receiver, &packets).unwrap(), 9);
    let joined = [0..1, 1..4, 4..5, 5..8, 8..9].map(|range| (None, payloads[range].to_vec()));
    assert_eq!(GIVEN.take(), joined);
}

/// Linux refuses segmentation without checksums. So a send of several datagrams fails as
/// with a card that has no checksum offload, and one of a single datagram goes out.
#[cfg(target_os = "linux")]
fn refuse_segmentation(transport: &SocketTransport) {
    use std::os::fd::AsRawFd;
    for socket in transport.sockets().unwrap() {
        let on: libc::c_int = 1;
        // SAFETY: the option value is one live c_int, and its size is given.
        let result = unsafe {
            libc::setsockopt(
                socket.as_raw_fd(),
                libc::SOL_SOCKET,
                libc::SO_NO_CHECK,
                (&raw const on).cast(),
                std::mem::size_of_val(&on) as _,
            )
        };
        assert_eq!(result, 0);
    }
}

/// A transport that joins datagrams on loopback too, where users' senders don't.
#[cfg(any(target_os = "linux", windows))]
fn segmented(destination: SocketAddrV4) -> SocketTransport {
    let transport = SocketTransport::new(Destinations::Receiver(destination), true, 64).unwrap();
    let receiver = transport.receiver.as_ref().unwrap();
    receiver.spares_this_computer.set(false);
    transport
}

#[test]
fn every_way_to_send_delivers_the_same_datagrams_in_order() {
    let receiver = UdpSocket::bind("127.0.0.1:0").unwrap();
    socket2::SockRef::from(&receiver)
        .set_recv_buffer_size(1024 * 1024)
        .unwrap();
    receiver
        .set_read_timeout(Some(Duration::from_secs(2)))
        .unwrap();
    let destination = ipv4(receiver.local_addr().unwrap());
    let open = |destinations, batched| SocketTransport::new(destinations, batched, 64).unwrap();
    let mut ways = vec![
        (
            "one by one",
            open(Destinations::Receiver(destination), false),
        ),
        ("batched", open(Destinations::Receiver(destination), true)),
        (
            "one by one, not connected",
            open(Destinations::Groups, false),
        ),
        ("batched, not connected", open(Destinations::Groups, true)),
    ];
    #[cfg(any(target_os = "linux", windows))]
    ways.push(("segmented", segmented(destination)));
    #[cfg(target_os = "linux")]
    {
        let refused = segmented(destination);
        refuse_segmentation(&refused);
        ways.push(("refused", refused));
    }
    for (way, transport) in &mut ways {
        for sizes in batches() {
            let payloads = datagrams(&sizes);
            let packets = to(destination, &payloads);
            let allocations = crate::buffer::test_allocation_count();
            let sent = transport.send_batch(&packets, &mut a_second()).unwrap();
            assert_eq!(crate::buffer::test_allocation_count(), allocations);
            assert_eq!(sent, sizes.len(), "{way}: {sizes:?}");
            for payload in &payloads {
                let mut bytes = [0; 2048];
                let n = receiver.recv(&mut bytes).unwrap();
                assert!(&bytes[..n] == payload, "{way}: {sizes:?}");
            }
        }
        // Nothing came twice.
        receiver.set_nonblocking(true).unwrap();
        assert!(receiver.recv(&mut [0; 8]).is_err(), "{way}");
        receiver.set_nonblocking(false).unwrap();
    }
}

#[cfg(target_os = "linux")]
#[test]
fn a_refused_send_goes_again_at_once_and_the_socket_remembers_it() {
    let receiver = UdpSocket::bind("127.0.0.1:0").unwrap();
    receiver
        .set_read_timeout(Some(Duration::from_secs(2)))
        .unwrap();
    let destination = ipv4(receiver.local_addr().unwrap());
    // The first goes out alone, so the refusal comes in the middle of the batch.
    let payloads = datagrams(&[5, 638, 638, 638, 20]);
    let mut output = Output::new(segmented(destination), destination);
    // The system refuses within the call, so nothing here depends on the time. And it
    // refuses only joined datagrams, so the calls say whether they were joined.
    let calls = |output: &mut Output<SocketTransport>| {
        let before = output.transport.syscalls.get();
        output.send_frame(&payloads).unwrap();
        for payload in &payloads {
            let mut buffer = [0; 65535];
            let size = receiver.recv(&mut buffer).unwrap();
            assert_eq!(buffer[..size], payload[..]);
        }
        output.transport.syscalls.get() - before
    };
    assert_eq!(calls(&mut output), 1);
    refuse_segmentation(&output.transport);
    // What went, what was refused, and the rest again; and then no more attempts.
    assert_eq!(calls(&mut output), 3);
    assert_eq!(calls(&mut output), 1);
    assert_eq!(output.counters.datagrams, 3 * payloads.len() as u64);
    assert_eq!(output.counters.bytes, 3 * (5 + 3 * 638 + 20));
    assert_eq!(output.counters.errors, 0);
}

/// The kernel drops a send as a whole, so its count is that of all its datagrams.
#[cfg(target_os = "linux")]
#[test]
fn a_full_device_queue_takes_all_datagrams_of_one_send() {
    let destination = "127.0.0.1:9".parse().unwrap();
    let receiver = ReceiverSocket::open(destination).unwrap();
    let payloads = datagrams(&[638, 638, 20, 638]);
    let packets = to(destination, &payloads);
    let full = || Err(io::Error::from_raw_os_error(libc::ENOBUFS));
    assert_eq!(receiver.settle(full(), &packets, false).unwrap(), 3);
    receiver.segmentation.set(false);
    assert_eq!(receiver.settle(full(), &packets, false).unwrap(), 1);
}
