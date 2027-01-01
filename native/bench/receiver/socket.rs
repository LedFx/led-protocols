//! A UDP socket of 127.0.0.1 that says when each datagram arrived.
use crate::recording::LOOPBACK;
use std::{
    io,
    net::{SocketAddr, SocketAddrV4, UdpSocket},
    time::SystemTime,
};

const LARGEST: usize = 65535;

pub struct Receiver {
    socket: UdpSocket,
    portable: Vec<u8>,
    pub backend: &'static str,
    /// Whose clock gives the times: the kernel's as it takes the datagram from the
    /// network, or the program's when it reads it.
    pub clock: &'static str,
    #[cfg(target_os = "linux")]
    batch: Option<linux::Batch>,
}

impl Receiver {
    /// Listen on a port, or on a free one with 0.
    pub fn new(port: u16, batched: bool) -> io::Result<Self> {
        let socket = UdpSocket::bind((LOOPBACK, port))?;
        socket.set_nonblocking(true)?;
        socket2::SockRef::from(&socket).set_recv_buffer_size(16 * 1024 * 1024)?;
        #[cfg(target_os = "linux")]
        let batch = batched.then(|| linux::Batch::new(&socket)).transpose()?;
        let batched = batched && cfg!(target_os = "linux");
        Ok(Self {
            socket,
            portable: vec![0; LARGEST],
            backend: if batched { "recvmmsg" } else { "portable" },
            clock: if batched { "SO_TIMESTAMPNS" } else { "program" },
            #[cfg(target_os = "linux")]
            batch,
        })
    }

    pub fn port(&self) -> io::Result<u16> {
        Ok(self.socket.local_addr()?.port())
    }

    pub fn buffer_size(&self) -> io::Result<usize> {
        socket2::SockRef::from(&self.socket).recv_buffer_size()
    }

    /// The datagrams that came when the socket had no room. Linux only.
    pub fn kernel_drops(&self) -> Option<u64> {
        #[cfg(target_os = "linux")]
        return linux::drops(&self.socket);
        #[cfg(not(target_os = "linux"))]
        None
    }

    /// Give what has arrived to `feed`: the content, the sender, and the nanoseconds
    /// since 1970. An error of the kind WouldBlock says that nothing has.
    pub fn receive(&mut self, mut feed: impl FnMut(&[u8], SocketAddrV4, u64)) -> io::Result<()> {
        #[cfg(target_os = "linux")]
        if let Some(batch) = &mut self.batch {
            return batch.receive(&self.socket, feed);
        }
        let (size, from) = self.socket.recv_from(&mut self.portable)?;
        let SocketAddr::V4(from) = from else {
            return Err(io::Error::other("a datagram that isn't IPv4"));
        };
        let now = SystemTime::now()
            .duration_since(SystemTime::UNIX_EPOCH)
            .map_err(io::Error::other)?;
        feed(&self.portable[..size], from, now.as_nanos() as u64);
        Ok(())
    }
}

#[cfg(target_os = "linux")]
mod linux {
    use super::LARGEST;
    use std::{
        io, mem,
        net::{Ipv4Addr, SocketAddrV4, UdpSocket},
        os::fd::AsRawFd,
        ptr,
    };

    const BATCH: usize = 64;
    /// Room for one control message with a time, aligned as the kernel wants it.
    type Control = [u64; 8];

    pub struct Batch {
        buffers: Vec<Vec<u8>>,
        addresses: Vec<libc::sockaddr_in>,
        controls: Vec<Control>,
    }

    impl Batch {
        pub fn new(socket: &UdpSocket) -> io::Result<Self> {
            let on: libc::c_int = 1;
            // SAFETY: the option takes an int, which lives through the call.
            let result = unsafe {
                libc::setsockopt(
                    socket.as_raw_fd(),
                    libc::SOL_SOCKET,
                    libc::SO_TIMESTAMPNS,
                    ptr::from_ref(&on).cast(),
                    mem::size_of_val(&on) as libc::socklen_t,
                )
            };
            if result != 0 {
                return Err(io::Error::last_os_error());
            }
            Ok(Self {
                buffers: vec![vec![0; LARGEST]; BATCH],
                // SAFETY: a sockaddr_in of zeros is valid.
                addresses: vec![unsafe { mem::zeroed() }; BATCH],
                controls: vec![Control::default(); BATCH],
            })
        }

        pub fn receive(
            &mut self,
            socket: &UdpSocket,
            mut feed: impl FnMut(&[u8], SocketAddrV4, u64),
        ) -> io::Result<()> {
            let mut parts: Vec<libc::iovec> = self
                .buffers
                .iter_mut()
                .map(|buffer| libc::iovec {
                    iov_base: buffer.as_mut_ptr().cast(),
                    iov_len: buffer.len(),
                })
                .collect();
            let mut messages: Vec<libc::mmsghdr> = parts
                .iter_mut()
                .zip(&mut self.addresses)
                .zip(&mut self.controls)
                .map(|((part, address), control)| {
                    // SAFETY: an mmsghdr of zeros is valid, and has private padding on
                    // some systems, so that it can't be written as a literal.
                    let mut message: libc::mmsghdr = unsafe { mem::zeroed() };
                    message.msg_hdr.msg_name = ptr::from_mut(address).cast();
                    message.msg_hdr.msg_namelen = mem::size_of_val(address) as _;
                    message.msg_hdr.msg_iov = part;
                    message.msg_hdr.msg_iovlen = 1;
                    message.msg_hdr.msg_control = ptr::from_mut(control).cast();
                    message.msg_hdr.msg_controllen = mem::size_of_val(control) as _;
                    message
                })
                .collect();
            // SAFETY: every message points to buffers, addresses and control messages
            // that self and this function own, and that nobody else touches until the
            // call is back. It doesn't keep the pointers.
            let count = unsafe {
                libc::recvmmsg(
                    socket.as_raw_fd(),
                    messages.as_mut_ptr(),
                    BATCH as _,
                    libc::MSG_DONTWAIT as _,
                    ptr::null_mut(),
                )
            };
            if count < 0 {
                return Err(io::Error::last_os_error());
            }
            for (index, message) in messages[..count as usize].iter().enumerate() {
                let address = self.addresses[index];
                feed(
                    &self.buffers[index][..message.msg_len as usize],
                    SocketAddrV4::new(
                        Ipv4Addr::from(address.sin_addr.s_addr.to_ne_bytes()),
                        u16::from_be(address.sin_port),
                    ),
                    arrival(&message.msg_hdr)?,
                );
            }
            Ok(())
        }
    }

    fn arrival(message: &libc::msghdr) -> io::Result<u64> {
        // SAFETY: the kernel has filled the control messages that the header points to,
        // and the macros stay within their length. The time may lie unaligned.
        unsafe {
            let mut control = libc::CMSG_FIRSTHDR(message);
            while !control.is_null() {
                if (*control).cmsg_level == libc::SOL_SOCKET
                    && (*control).cmsg_type == libc::SCM_TIMESTAMPNS
                {
                    let time: libc::timespec = ptr::read_unaligned(libc::CMSG_DATA(control).cast());
                    return Ok(time.tv_sec as u64 * 1_000_000_000 + time.tv_nsec as u64);
                }
                control = libc::CMSG_NXTHDR(message, control);
            }
        }
        Err(io::Error::other("a datagram without its time of arrival"))
    }

    pub fn drops(socket: &UdpSocket) -> Option<u64> {
        let link = std::fs::read_link(format!("/proc/self/fd/{}", socket.as_raw_fd())).ok()?;
        let inode = link.to_str()?.strip_prefix("socket:[")?.strip_suffix(']')?;
        let table = std::fs::read_to_string("/proc/self/net/udp").ok()?;
        table.lines().skip(1).find_map(|line| {
            let fields: Vec<_> = line.split_whitespace().collect();
            (fields.get(9) == Some(&inode)).then(|| fields.last()?.parse().ok())?
        })
    }
}
