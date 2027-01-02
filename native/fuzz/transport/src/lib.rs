//! The UDP transport and the recorder's socket, as they are in the library, with programs
//! that try them out. `libc` is the crate in `system`, which checks what the two give the
//! operating system and can refuse it. Nothing here needs Python.
#![allow(dead_code)] // the library has more callers

#[path = "../../../src/deadline.rs"]
mod deadline;
#[cfg(test)]
#[allow(unused_imports)] // a macro for the library's other files
#[path = "../../../src/output.rs"]
mod output;
#[path = "../../../bench/receiver/recording.rs"]
mod recording;
#[path = "../../../src/refused.rs"]
mod refused;
#[path = "../../../bench/receiver/socket.rs"]
mod socket;
#[cfg(not(miri))]
#[allow(unused_imports)] // the time of a frame, for the library
#[path = "../../../src/transport.rs"]
mod transport;
/// See `build.rs`.
#[cfg(miri)]
#[allow(unused_imports)]
mod transport {
    include!(concat!(env!("OUT_DIR"), "/transport.rs"));
}

/// There is one `system`, which starts anew for each program.
fn one_at_a_time() -> std::sync::MutexGuard<'static, ()> {
    static ONE: std::sync::Mutex<()> = std::sync::Mutex::new(());
    let one = ONE
        .lock()
        .unwrap_or_else(std::sync::PoisonError::into_inner);
    *libc::plan::system() = libc::plan::System::default();
    one
}

mod input;
pub mod receive;
pub mod send;

/// The library's tests of the transport count allocations. Its own run does that.
#[cfg(test)]
mod buffer {
    pub fn test_allocation_count() -> usize {
        0
    }
}
