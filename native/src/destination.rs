//! Destination arguments: the strings accepted before, or `ipaddress` objects,
//! which pyo3 converts to `std::net::IpAddr` without a round trip through `str`.
use pyo3::{exceptions::PyValueError, prelude::*};
use std::net::{IpAddr, SocketAddrV4};

/// The UDP engines bind one IPv4 socket and build IPv4 socket addresses for
/// every datagram, so an IPv6 destination is refused before anything opens.
pub const IPV6_UNSUPPORTED: &str =
    "IPv6 destinations are not supported: the UDP transport sends over IPv4 only";

/// A UDP engine's destination: `"address:port"` as before, or an
/// `(IPv4Address | IPv6Address, port)` pair.
#[derive(FromPyObject)]
pub enum SocketDestination {
    #[pyo3(annotation = "str")]
    Text(String),
    #[pyo3(annotation = "tuple[IPv4Address | IPv6Address, int]")]
    Address(IpAddr, u16),
}

impl SocketDestination {
    /// The IPv4 socket address to send to. `invalid` is the error for a string
    /// that is not an IPv4 socket address, as each engine reported before.
    pub fn ipv4(&self, invalid: &'static str) -> PyResult<SocketAddrV4> {
        match self {
            Self::Text(text) => text.parse().map_err(|_| PyValueError::new_err(invalid)),
            Self::Address(IpAddr::V4(address), port) => Ok(SocketAddrV4::new(*address, *port)),
            Self::Address(IpAddr::V6(_), _) => Err(PyValueError::new_err(IPV6_UNSUPPORTED)),
        }
    }

    /// The one receiver of an engine, or for a test the loopback address `instead`.
    pub fn receiver(&self, instead: Option<Self>) -> PyResult<SocketAddrV4> {
        let receiver = self.ipv4("invalid IPv4 destination")?;
        let receiver = Self::loopback(instead)?.unwrap_or(receiver);
        if receiver.port() == 0 {
            return Err(PyValueError::new_err("invalid port"));
        }
        Ok(receiver)
    }

    /// Where a test sends everything instead. Never an address on the network.
    pub fn loopback(instead: Option<Self>) -> PyResult<Option<SocketAddrV4>> {
        let Some(instead) = instead else {
            return Ok(None);
        };
        let address = instead.ipv4("invalid override")?;
        if !address.ip().is_loopback() {
            return Err(PyValueError::new_err("override must be loopback"));
        }
        Ok(Some(address))
    }
}

/// A Hue bridge address: a numeric IP string as before, or an
/// `IPv4Address | IPv6Address`. Both families work: Hue binds its socket to
/// match the bridge's.
#[derive(FromPyObject)]
pub enum IpDestination {
    #[pyo3(annotation = "str")]
    Text(String),
    #[pyo3(annotation = "IPv4Address | IPv6Address")]
    Address(IpAddr),
}

impl IpDestination {
    /// The address, or `None` for a string that is not a numeric IP address.
    pub fn ip(&self) -> Option<IpAddr> {
        match self {
            Self::Text(text) => text.parse().ok(),
            Self::Address(address) => Some(*address),
        }
    }
}
