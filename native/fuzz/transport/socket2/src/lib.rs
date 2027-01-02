//! `socket2` itself, or for Miri, which knows none of these options, what the transport uses
//! of it.
#[cfg(miri)]
pub use miri::SockRef;
#[cfg(not(miri))]
pub use socket2::*;

#[cfg(miri)]
mod miri {
    use std::{io, marker::PhantomData, net::Ipv4Addr, net::UdpSocket};

    pub struct SockRef<'s>(PhantomData<&'s UdpSocket>);
    impl<'s> From<&'s UdpSocket> for SockRef<'s> {
        fn from(_: &'s UdpSocket) -> Self {
            Self(PhantomData)
        }
    }
    impl SockRef<'_> {
        pub fn send_buffer_size(&self) -> io::Result<usize> {
            Ok(212_992)
        }
        pub fn recv_buffer_size(&self) -> io::Result<usize> {
            Ok(212_992)
        }
        pub fn set_send_buffer_size(&self, _: usize) -> io::Result<()> {
            Ok(())
        }
        pub fn set_recv_buffer_size(&self, _: usize) -> io::Result<()> {
            Ok(())
        }
        pub fn set_multicast_if_v4(&self, _: &Ipv4Addr) -> io::Result<()> {
            Ok(())
        }
    }
}
