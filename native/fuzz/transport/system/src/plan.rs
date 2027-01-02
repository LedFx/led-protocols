//! What the system does with the next calls, and what it was given.
use std::collections::VecDeque;
use std::net::SocketAddrV4;
use std::sync::{Mutex, MutexGuard, PoisonError};

#[derive(Clone, Copy, Debug)]
pub enum Step {
    /// Leave it to the real system.
    Pass,
    /// Take so many messages at most.
    Accept(usize),
    /// Fail with this number, and do nothing.
    Fail(i32),
}

/// An entry of a socket's error queue.
#[derive(Clone, Copy, Debug)]
pub struct Report {
    pub origin: u8,
    pub kind: u8,
    pub code: u8,
    pub number: u32,
    /// Another control message comes first.
    pub second: bool,
    /// The control message with the error is there. Without it there is nothing to read.
    pub error: bool,
    /// The first call is interrupted.
    pub interrupted: bool,
}

/// A datagram that the system took. `to` is None on a connected socket.
#[derive(Debug)]
pub struct Sent {
    pub to: Option<SocketAddrV4>,
    pub bytes: Vec<u8>,
    /// The system dropped it and said so (ENOBUFS).
    pub lost: bool,
}

#[derive(Default)]
pub struct System {
    pub sends: VecDeque<Step>,
    pub waits: VecDeque<Step>,
    pub reads: VecDeque<Step>,
    pub reports: VecDeque<Report>,
    /// Another control message comes before the time of each datagram that is read.
    pub doubled: bool,
    /// Linux before 4.18 doesn't know UDP_SEGMENT.
    pub old: bool,
    /// What was sent since a program began to ask for it.
    pub sent: Option<Vec<Sent>>,
}

static SYSTEM: Mutex<Option<System>> = Mutex::new(None);

pub struct Guard(MutexGuard<'static, Option<System>>);
impl std::ops::Deref for Guard {
    type Target = System;
    fn deref(&self) -> &System {
        self.0.as_ref().unwrap()
    }
}
impl std::ops::DerefMut for Guard {
    fn deref_mut(&mut self) -> &mut System {
        self.0.as_mut().unwrap()
    }
}

/// The one system of this process.
pub fn system() -> Guard {
    let mut system = SYSTEM.lock().unwrap_or_else(PoisonError::into_inner);
    system.get_or_insert_default();
    Guard(system)
}

/// Whether `System::sent` has every datagram. Elsewhere the program sees only what arrives.
pub const SEES_EVERY_SEND: bool = cfg!(all(target_os = "linux", not(miri)));
