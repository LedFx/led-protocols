use crate::plan::{Report, Sent, Step, system};
use libc::*;
use std::mem::{size_of, zeroed};
use std::net::{Ipv4Addr, SocketAddrV4};
use std::{ptr, slice};

/// The most datagrams that Linux before 6.9 cuts a message into.
const MAX_SEGMENTS: usize = 64;

fn fail(number: c_int) -> c_int {
    // SAFETY: the pointer is to this thread's errno.
    unsafe { *__errno_location() = number };
    -1
}

fn errno() -> c_int {
    // SAFETY: the pointer is to this thread's errno.
    unsafe { *__errno_location() }
}

/// The datagrams of one message, read as the kernel reads it.
unsafe fn read(message: &msghdr) -> (Option<SocketAddrV4>, Vec<Vec<u8>>) {
    let to = if message.msg_name.is_null() {
        None
    } else {
        assert_eq!(message.msg_namelen as usize, size_of::<sockaddr_in>());
        // SAFETY: it isn't null, so the caller's message says that an address is there, and
        // it has the length of one.
        let address = unsafe { *message.msg_name.cast::<sockaddr_in>() };
        assert_eq!(address.sin_family as c_int, AF_INET);
        assert_eq!(address.sin_zero, [0; 8]);
        Some(SocketAddrV4::new(
            Ipv4Addr::from(address.sin_addr.s_addr.to_ne_bytes()),
            u16::from_be(address.sin_port),
        ))
    };
    assert_eq!(message.msg_flags, 0);
    // SAFETY: the caller's message says that so many parts are there.
    let parts = unsafe { slice::from_raw_parts(message.msg_iov, message.msg_iovlen as usize) };
    let parts: Vec<Vec<u8>> = parts
        .iter()
        // SAFETY: each part says that so many bytes are there.
        .map(|part| unsafe { slice::from_raw_parts(part.iov_base.cast::<u8>(), part.iov_len) })
        .map(<[u8]>::to_vec)
        .collect();
    assert!(!parts.is_empty());
    if message.msg_control.is_null() {
        assert_eq!(message.msg_controllen as usize, 0);
        assert_eq!(parts.len(), 1, "one datagram out of several");
        return (to, parts);
    }

    assert!(!system().old, "this Linux would send all as one datagram");
    // SAFETY: the macros stay within the length of the control message, which is the caller's.
    let size = unsafe {
        // With the padding after it, also where the C library's header has less of that.
        let padded = CMSG_SPACE(size_of::<u16>() as _) as usize;
        assert_eq!(message.msg_controllen as usize, padded);
        let header = CMSG_FIRSTHDR(message);
        assert!(header.is_aligned());
        assert_eq!(
            (*header).cmsg_len as usize,
            CMSG_LEN(size_of::<u16>() as _) as usize
        );
        assert_eq!((*header).cmsg_level, SOL_UDP);
        assert_eq!((*header).cmsg_type, UDP_SEGMENT);
        assert!(CMSG_NXTHDR(message, header).is_null());
        usize::from(*CMSG_DATA(header).cast::<u16>())
    };
    // Cut at every `size` bytes, the parts must come out as they went in.
    assert!(size > 0 && parts.len() <= MAX_SEGMENTS);
    let (last, others) = parts.split_last().unwrap();
    assert!(others.iter().all(|part| part.len() == size));
    assert!((1..=size).contains(&last.len()));
    (to, parts)
}

fn took(to: Option<SocketAddrV4>, parts: Vec<Vec<u8>>, lost: bool) {
    if let Some(sent) = &mut system().sent {
        sent.extend(parts.into_iter().map(|bytes| Sent { to, bytes, lost }));
    }
}

pub unsafe fn sendmmsg(
    socket: c_int,
    messages: *mut mmsghdr,
    count: c_uint,
    flags: c_int,
) -> c_int {
    assert_eq!(flags, MSG_DONTWAIT);
    assert!((1..=1024).contains(&count));
    // SAFETY: the caller says that so many messages are there, and may be written.
    let headers = unsafe { slice::from_raw_parts_mut(messages, count as usize) };
    let mut given: Vec<_> = headers
        .iter()
        // SAFETY: as the caller says of each message.
        .map(|header| unsafe { read(&header.msg_hdr) })
        .collect();
    let step = system().sends.pop_front().unwrap_or(Step::Pass);
    let accepted = match step {
        Step::Pass => headers.len(),
        Step::Accept(most) => most.min(headers.len()),
        Step::Fail(number) => {
            // What a full device queue drops is gone. Only a socket with IP_RECVERR, which
            // is the connected one, hears of it.
            if number == ENOBUFS && given[0].0.is_none() {
                let (to, parts) = given.swap_remove(0);
                took(to, parts, true);
            }
            system().refused = Some(number);
            return fail(number);
        }
    };
    if accepted == 0 {
        system().refused = Some(0);
        return 0;
    }
    // SAFETY: as the caller says, for some of the messages.
    let result = unsafe { forward(socket, &mut headers[..accepted], flags) };
    system().refused = (result < 0).then(errno);
    for (header, (to, parts)) in headers.iter().zip(given).take(result.max(0) as usize) {
        let bytes: usize = parts.iter().map(Vec::len).sum();
        assert_eq!(header.msg_len as usize, bytes);
        took(to, parts, false);
    }
    result
}

#[cfg(not(miri))]
unsafe fn forward(socket: c_int, headers: &mut [mmsghdr], flags: c_int) -> c_int {
    // SAFETY: as the caller says.
    unsafe { libc::sendmmsg(socket, headers.as_mut_ptr(), headers.len() as _, flags as _) }
}
/// Miri has no sendmmsg. Each datagram goes alone.
#[cfg(miri)]
unsafe fn forward(socket: c_int, headers: &mut [mmsghdr], _: c_int) -> c_int {
    for (done, header) in headers.iter_mut().enumerate() {
        let message = &header.msg_hdr;
        let mut total = 0;
        for index in 0..message.msg_iovlen as usize {
            // SAFETY: `read` has gone through the same parts.
            let result = unsafe {
                let part = *message.msg_iov.add(index);
                if message.msg_name.is_null() {
                    libc::send(socket, part.iov_base, part.iov_len, 0)
                } else {
                    let (name, length) = (message.msg_name.cast(), message.msg_namelen);
                    libc::sendto(socket, part.iov_base, part.iov_len, 0, name, length)
                }
            };
            if result < 0 {
                return if done > 0 { done as c_int } else { -1 };
            }
            total += result as c_uint;
        }
        header.msg_len = total;
    }
    headers.len() as c_int
}

/// The standard library's sends come here too, since the program's own symbols go first.
#[cfg(not(miri))]
#[unsafe(no_mangle)]
pub unsafe extern "C" fn send(
    socket: c_int,
    data: *const c_void,
    length: size_t,
    flags: c_int,
) -> ssize_t {
    // SAFETY: as the caller says.
    unsafe { sendto(socket, data, length, flags, ptr::null(), 0) }
}
#[cfg(not(miri))]
#[unsafe(no_mangle)]
pub unsafe extern "C" fn sendto(
    socket: c_int,
    data: *const c_void,
    length: size_t,
    flags: c_int,
    address: *const sockaddr,
    address_length: socklen_t,
) -> ssize_t {
    let asked = system().sent.is_some();
    let step = if asked {
        system().sends.pop_front()
    } else {
        None
    };
    // SAFETY: the caller says that so many bytes are there.
    let bytes = || unsafe { slice::from_raw_parts(data.cast::<u8>(), length) }.to_vec();
    if let Some(Step::Fail(number)) = step {
        if number == ENOBUFS && address.is_null() {
            took(None, vec![bytes()], true);
        }
        system().refused = Some(number);
        return fail(number) as ssize_t;
    }
    // SAFETY: as the caller says.
    let result = unsafe {
        syscall(
            SYS_sendto,
            socket,
            data,
            length,
            flags,
            address,
            address_length,
        )
    } as ssize_t;
    if asked {
        system().refused = (result < 0).then(errno);
    }
    if asked && result >= 0 {
        assert_eq!(result as usize, length);
        let to = if address.is_null() {
            None
        } else {
            // SAFETY: it isn't null, as it is from `send`, so the caller says that an address
            // is there. It is an IPv4 one, since the transport has no other sockets.
            let address = unsafe { ptr::read_unaligned(address.cast::<sockaddr_in>()) };
            Some(SocketAddrV4::new(
                Ipv4Addr::from(address.sin_addr.s_addr.to_ne_bytes()),
                u16::from_be(address.sin_port),
            ))
        };
        took(to, vec![bytes()], false);
    }
    result
}

/// A bind that asks for nothing is left to Linux, which does it on the first send or
/// connect. Under WSL2 the call takes a millisecond, most of a program's time.
#[cfg(not(miri))]
#[unsafe(no_mangle)]
pub unsafe extern "C" fn bind(
    socket: c_int,
    address: *const sockaddr,
    address_length: socklen_t,
) -> c_int {
    if address_length as usize == size_of::<sockaddr_in>() {
        // SAFETY: the caller says that an address of this length is there.
        let asked = unsafe { ptr::read_unaligned(address.cast::<sockaddr_in>()) };
        if c_int::from(asked.sin_family) == AF_INET
            && asked.sin_port == 0
            && asked.sin_addr.s_addr == INADDR_ANY
        {
            return 0;
        }
    }
    // SAFETY: as the caller says.
    unsafe { syscall(SYS_bind, socket, address, address_length) as c_int }
}

/// Gives the socket the address that the program wants for it, and sees whether the socket is
/// then connected to itself.
#[cfg(not(miri))]
#[unsafe(no_mangle)]
pub unsafe extern "C" fn connect(
    socket: c_int,
    address: *const sockaddr,
    address_length: socklen_t,
) -> c_int {
    let length = size_of::<sockaddr_in>() as socklen_t;
    if let Some(own) = system().own.take() {
        // SAFETY: an address of zeros is valid.
        let mut wanted: sockaddr_in = unsafe { zeroed() };
        wanted.sin_family = AF_INET as sa_family_t;
        wanted.sin_port = own.port().to_be();
        wanted.sin_addr.s_addr = u32::from_ne_bytes(own.ip().octets());
        // If another program has it by now, Linux chooses one.
        // SAFETY: the address is there for the call.
        unsafe { syscall(SYS_bind, socket, &raw const wanted, length) };
    }
    // SAFETY: as the caller says.
    let result = unsafe { syscall(SYS_connect, socket, address, address_length) as c_int };
    if result == 0 && address_length == length {
        // SAFETY: an address of zeros is valid.
        let mut own: sockaddr_in = unsafe { zeroed() };
        let mut room = length;
        // SAFETY: the system writes at most `room` bytes, and the caller says that an address
        // of this length is there.
        let (found, peer) = unsafe {
            (
                getsockname(socket, (&raw mut own).cast(), &raw mut room),
                ptr::read_unaligned(address.cast::<sockaddr_in>()),
            )
        };
        assert_eq!(found, 0);
        let same = own.sin_port == peer.sin_port && own.sin_addr.s_addr == peer.sin_addr.s_addr;
        system().itself |= same;
    }
    result
}

/// Reads the error queue, as the transport does.
pub unsafe fn recvmsg(socket: c_int, message: *mut msghdr, flags: c_int) -> ssize_t {
    assert_eq!(flags, MSG_ERRQUEUE | MSG_DONTWAIT);
    let Some(report) = system().reports.pop_front() else {
        if cfg!(miri) {
            return fail(EAGAIN) as ssize_t;
        }
        // SAFETY: as the caller says.
        return unsafe { libc::recvmsg(socket, message, flags) };
    };
    if report.interrupted {
        system().reports.push_front(Report {
            interrupted: false,
            ..report
        });
        return fail(EINTR) as ssize_t;
    }
    // SAFETY: the caller says that the message, its parts and its control buffer are there
    // and may be written.
    unsafe {
        let message = &mut *message;
        assert!(message.msg_control.is_aligned());
        let (buffer, length) = control(report);
        let written = length.min(message.msg_controllen as usize);
        ptr::copy_nonoverlapping(
            buffer.as_ptr().cast(),
            message.msg_control.cast::<u8>(),
            written,
        );
        // The kernel may write to all of the room that it was given.
        message
            .msg_control
            .cast::<u8>()
            .add(written)
            .write_bytes(0xa5, message.msg_controllen as usize - written);
        message.msg_controllen = written as _;
        message.msg_flags = MSG_ERRQUEUE | if written < length { MSG_CTRUNC } else { 0 };
        let parts = slice::from_raw_parts(message.msg_iov, message.msg_iovlen as usize);
        for part in parts {
            part.iov_base.cast::<u8>().write_bytes(0x5a, part.iov_len);
        }
        parts.iter().map(|part| part.iov_len).sum::<usize>() as ssize_t
    }
}

/// The control messages that the kernel makes of a report, and their length.
fn control(report: Report) -> ([u64; 16], usize) {
    let mut buffer = [0u64; 16];
    let mut length = 0;
    let mut add = |level, kind, size: usize| {
        // SAFETY: the two messages have room in the buffer, one after the other. A header
        // of zeros is valid.
        unsafe {
            let start = buffer.as_mut_ptr().cast::<u8>().add(length);
            let mut header: cmsghdr = zeroed();
            header.cmsg_len = CMSG_LEN(size as _) as _;
            header.cmsg_level = level;
            header.cmsg_type = kind;
            start.cast::<cmsghdr>().write(header);
            length += CMSG_SPACE(size as _) as usize;
            CMSG_DATA(start.cast())
        }
    };
    if report.second {
        add(SOL_SOCKET, SCM_TIMESTAMPNS, size_of::<timespec>());
    }
    if !report.error {
        return (buffer, length);
    }
    // The error, and the address of who reported it.
    let size = size_of::<sock_extended_err>() + size_of::<sockaddr_in>();
    let data = add(IPPROTO_IP, IP_RECVERR, size);
    // SAFETY: the message has room for it.
    unsafe {
        data.cast::<sock_extended_err>()
            .write_unaligned(sock_extended_err {
                ee_errno: report.number,
                ee_origin: report.origin,
                ee_type: report.kind,
                ee_code: report.code,
                ee_pad: 0,
                ee_info: 0,
                ee_data: 0,
            });
    }
    (buffer, length)
}

pub unsafe fn recvmmsg(
    socket: c_int,
    messages: *mut mmsghdr,
    count: c_uint,
    flags: c_int,
    timeout: *mut timespec,
) -> c_int {
    assert_eq!(flags, MSG_DONTWAIT);
    assert!(timeout.is_null());
    // SAFETY: the caller says that so many messages are there, with room that may be written.
    let headers = unsafe { slice::from_raw_parts_mut(messages, count as usize) };
    for header in headers.iter() {
        let message = &header.msg_hdr;
        // SAFETY: as above.
        unsafe {
            message
                .msg_name
                .cast::<u8>()
                .write_bytes(0xa5, message.msg_namelen as usize);
            assert!(message.msg_control.cast::<cmsghdr>().is_aligned());
            message
                .msg_control
                .cast::<u8>()
                .write_bytes(0xa5, message.msg_controllen as usize);
            for part in slice::from_raw_parts(message.msg_iov, message.msg_iovlen as usize) {
                // All of it would take too long.
                part.iov_base.cast::<u8>().write_bytes(0xa5, 1);
                part.iov_base
                    .cast::<u8>()
                    .add(part.iov_len - 1)
                    .write_bytes(0xa5, 1);
            }
        }
    }
    let most = match system().reads.pop_front().unwrap_or(Step::Pass) {
        Step::Pass => headers.len(),
        Step::Accept(most) => most.clamp(1, headers.len()),
        Step::Fail(number) => return fail(number),
    };
    // SAFETY: as the caller says, for some of the messages.
    let count = unsafe { take(socket, &mut headers[..most], flags, timeout) };
    if system().doubled {
        for header in &mut headers[..count.max(0) as usize] {
            // SAFETY: Linux has just filled the control buffer, which the caller owns.
            unsafe { double(&mut header.msg_hdr) };
        }
    }
    count
}

/// Puts a control message with another type before those that are there.
unsafe fn double(message: &mut msghdr) {
    let (start, length) = (
        message.msg_control.cast::<u8>(),
        message.msg_controllen as usize,
    );
    // SAFETY: the recorder's buffer has room for two messages with a time.
    unsafe {
        let size = CMSG_SPACE(size_of::<timespec>() as _) as usize;
        assert_eq!(length, size);
        start.copy_to(start.add(size), length);
        (*start.cast::<cmsghdr>()).cmsg_type = SO_RXQ_OVFL;
    }
    message.msg_controllen = (2 * length) as _;
}

#[cfg(not(miri))]
unsafe fn take(
    socket: c_int,
    headers: &mut [mmsghdr],
    flags: c_int,
    timeout: *mut timespec,
) -> c_int {
    let count = headers.len() as _;
    // SAFETY: as the caller says.
    unsafe { libc::recvmmsg(socket, headers.as_mut_ptr(), count, flags as _, timeout) }
}
/// Miri has no recvmmsg. Each datagram is read alone, and has now as its time.
#[cfg(miri)]
unsafe fn take(socket: c_int, headers: &mut [mmsghdr], _: c_int, _: *mut timespec) -> c_int {
    let now = std::time::SystemTime::now()
        .duration_since(std::time::UNIX_EPOCH)
        .unwrap();
    for (done, header) in headers.iter_mut().enumerate() {
        let message = &mut header.msg_hdr;
        // SAFETY: `recvmmsg` has written to the same places.
        unsafe {
            let part = *message.msg_iov;
            let name = message.msg_name.cast();
            let size = &mut message.msg_namelen;
            let result = libc::recvfrom(socket, part.iov_base, part.iov_len, 0, name, size);
            if result < 0 {
                return if done > 0 { done as c_int } else { -1 };
            }
            header.msg_len = result as _;
            let mut control: cmsghdr = zeroed();
            control.cmsg_len = CMSG_LEN(size_of::<timespec>() as _) as _;
            control.cmsg_level = SOL_SOCKET;
            control.cmsg_type = SCM_TIMESTAMPNS;
            message.msg_control.cast::<cmsghdr>().write(control);
            let mut time: timespec = zeroed();
            time.tv_sec = now.as_secs() as _;
            time.tv_nsec = now.subsec_nanos() as _;
            CMSG_DATA(message.msg_control.cast())
                .cast::<timespec>()
                .write_unaligned(time);
            message.msg_controllen = CMSG_SPACE(size_of::<timespec>() as _) as _;
        }
    }
    headers.len() as c_int
}

/// The transport waits until one socket takes more.
pub unsafe fn poll(fds: *mut pollfd, count: nfds_t, timeout: c_int) -> c_int {
    assert_eq!(count, 1);
    assert!(timeout >= 1);
    // SAFETY: the caller says that one is there, and may be written.
    let fd = unsafe { &mut *fds };
    assert!(fd.events == POLLOUT && fd.revents == 0);
    match system().waits.pop_front().unwrap_or(Step::Pass) {
        // SAFETY: as the caller says.
        Step::Pass => unsafe { libc::poll(fds, count, timeout) },
        // The time is over.
        Step::Accept(0) => 0,
        Step::Accept(_) => {
            fd.revents = POLLERR;
            1
        }
        Step::Fail(number) => fail(number),
    }
}

/// Every option of the two sources is an int.
pub unsafe fn setsockopt(
    socket: c_int,
    level: c_int,
    name: c_int,
    value: *const c_void,
    length: socklen_t,
) -> c_int {
    assert_eq!(length as usize, size_of::<c_int>());
    // SAFETY: the caller says that so many bytes are there.
    let copy = unsafe { *value.cast::<c_int>() };
    if cfg!(miri) {
        return 0;
    }
    // SAFETY: the value lives through the call, and its size is given.
    unsafe { libc::setsockopt(socket, level, name, (&raw const copy).cast(), length) }
}
pub unsafe fn getsockopt(
    socket: c_int,
    level: c_int,
    name: c_int,
    value: *mut c_void,
    length: *mut socklen_t,
) -> c_int {
    // SAFETY: the caller says that the two are there and may be written.
    unsafe {
        assert_eq!(*length as usize, size_of::<c_int>());
        value.cast::<c_int>().write(0);
        if name == UDP_SEGMENT && system().old {
            return fail(ENOPROTOOPT);
        }
        if cfg!(miri) {
            return 0;
        }
        libc::getsockopt(socket, level, name, value, length)
    }
}
