use rtc_crypto::SecretVec;
use std::net::SocketAddr;
use std::sync::atomic::{AtomicBool, Ordering};
use std::sync::{Condvar, Mutex};
use std::time::Instant;
use std::{fmt, io};

pub enum HueError {
    Configuration(&'static str),
    Protocol(&'static str),
    /// The bridge ended the session, or refused one, with this TLS alert.
    Alert(u8),
    Io(io::Error),
    Timeout,
    /// `close` was called.
    Closed,
    /// The program wants to stop: Ctrl-C.
    Interrupted,
    /// There was no session yet.
    Unconnected,
    /// The session has ended.
    Lost,
}

impl fmt::Display for HueError {
    fn fmt(&self, formatter: &mut fmt::Formatter<'_>) -> fmt::Result {
        formatter.write_str(match self {
            Self::Configuration(_) => "configuration",
            Self::Protocol(_) => "dtls",
            Self::Alert(_) => "alert",
            Self::Io(_) => "io",
            Self::Timeout => "timeout",
            Self::Closed => "closed",
            Self::Interrupted => "interrupted",
            Self::Unconnected => "unconnected",
            Self::Lost => "lost",
        })
    }
}

impl fmt::Debug for HueError {
    fn fmt(&self, formatter: &mut fmt::Formatter<'_>) -> fmt::Result {
        fmt::Display::fmt(self, formatter)
    }
}

impl std::error::Error for HueError {}

pub struct HueConfig {
    pub peer: SocketAddr,
    pub identity: Vec<u8>,
    /// This copy is overwritten in memory when it is dropped.
    pub key: SecretVec,
}

impl HueConfig {
    pub fn new(peer: SocketAddr, identity: Vec<u8>, key: Vec<u8>) -> Result<Self, HueError> {
        let key = SecretVec::new(key);
        if peer.port() == 0
            || identity.is_empty()
            || identity.len() > u16::MAX as usize
            || key.as_ref().is_empty()
            || key.as_ref().len() > u16::MAX as usize
        {
            return Err(HueError::Configuration("invalid configuration"));
        }
        Ok(Self {
            peer,
            identity,
            key,
        })
    }
}

pub struct Cancellation {
    cancelled: AtomicBool,
    mutex: Mutex<()>,
    wake: Condvar,
}

impl Cancellation {
    pub fn new() -> Self {
        Self {
            cancelled: AtomicBool::new(false),
            mutex: Mutex::new(()),
            wake: Condvar::new(),
        }
    }

    pub fn cancel(&self) {
        self.cancelled.store(true, Ordering::Release);
        // Synchronize notification with wait's predicate to prevent lost wakeups.
        let _guard = self.mutex.lock().unwrap_or_else(|error| error.into_inner());
        self.wake.notify_all();
    }

    pub fn cancelled(&self) -> bool {
        self.cancelled.load(Ordering::Acquire)
    }

    pub fn wait(&self, until: Instant) -> Result<(), HueError> {
        let guard = self.mutex.lock().map_err(|_| HueError::Closed)?;
        let (_guard, _) = self
            .wake
            .wait_timeout_while(
                guard,
                until.saturating_duration_since(Instant::now()),
                |_| !self.cancelled(),
            )
            .map_err(|_| HueError::Closed)?;
        if self.cancelled() {
            Err(HueError::Closed)
        } else {
            Ok(())
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn credentials_require_protocol_representable_lengths() {
        let peer = "127.0.0.1:2100".parse().unwrap();
        for length in [0, u16::MAX as usize, u16::MAX as usize + 1] {
            let identity = HueConfig::new(peer, vec![1; length], vec![2; 16]);
            let key = HueConfig::new(peer, vec![1; 8], vec![2; length]);
            let representable = length == u16::MAX as usize;
            assert_eq!(identity.is_ok(), representable, "identity length {length}");
            assert_eq!(key.is_ok(), representable, "key length {length}");
        }
    }
}
