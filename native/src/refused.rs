//! One error for a closed port on every system.
use std::io;

/// Windows reports a receiver's ICMP port-unreachable on a connected UDP socket
/// as WSAECONNRESET, where Linux and macOS report ECONNREFUSED. Report both as
/// refused: on UDP a reset can mean nothing else.
pub fn refused_not_reset(error: io::Error) -> io::Error {
    #[cfg(windows)]
    {
        const WSAECONNRESET: i32 = 10054;
        const WSAECONNREFUSED: i32 = 10061;
        if error.raw_os_error() == Some(WSAECONNRESET) {
            return io::Error::from_raw_os_error(WSAECONNREFUSED);
        }
    }
    error
}
