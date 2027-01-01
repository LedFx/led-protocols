//! Whether the other Python threads have to wait for the work on a frame.
//!
//! An engine lets the GIL go for its work. To take it back is cheap while no other thread
//! wants it, but takes up to 5 ms beside one that computes in Python: Python's switch
//! interval. So the work on a small frame keeps it, as it is over much sooner than that.
//!
//! Small is what takes less than 50 us on a desktop computer, a hundredth of that interval:
//! up to `QUICK_CHANNELS` to convert, and as many datagrams as `transport::QUICK_DATAGRAMS`.
//! That is at 60 frames a second, when the caches are cold. In a tight loop it is a tenth.
//!
//! What may wait never keeps the GIL: the lock of an engine, a socket that takes no more,
//! its connect, TLS and `close`.
use crate::{
    output::{lock, poisoned},
    transport::LetGo,
};
use pyo3::prelude::*;
use std::sync::Mutex;

/// 4,096 LEDs.
const QUICK_CHANNELS: usize = 4096 * 3;

/// Without a GIL there is nothing to wait for, and an attached thread holds up the others
/// when they have to pause.
fn keeps_gil(channels: usize) -> bool {
    channels <= QUICK_CHANNELS && !cfg!(Py_GIL_DISABLED)
}

/// Encode so many channels. This sends nothing.
pub fn encoding<R: Send>(py: Python<'_>, channels: usize, encode: impl FnOnce() -> R + Send) -> R {
    if keeps_gil(channels) {
        encode()
    } else {
        py.detach(encode)
    }
}

/// What an engine has behind its lock.
pub trait Sends: Send {
    /// `DatagramTransport::keep_gil` of its transport, if it has one.
    fn keep_gil(&mut self, _let_go: Option<LetGo>) {}
}

/// Convert so many channels and send them, with a state whose lock is held.
pub fn work<S: Sends, R: Send>(
    py: Python<'_>,
    state: &mut S,
    channels: usize,
    send: impl FnOnce(&mut S) -> R + Send,
) -> R {
    if keeps_gil(channels) {
        with_gil(state, send)
    } else {
        py.detach(|| send(state))
    }
}

/// The same for a part, which has a lock of its own: only it is locked for the conversion,
/// so that the others go on, and `send` then asks for the lock of the engine.
pub fn part_work<P: Send, S: Sends, R: Send>(
    py: Python<'_>,
    part: &mut P,
    channels: usize,
    engine: &Mutex<S>,
    send: impl FnOnce(&mut P, EngineLock<'_, '_, S>) -> PyResult<R> + Send,
) -> PyResult<R> {
    if keeps_gil(channels) {
        let gil = Some(py);
        send(part, EngineLock { engine, gil })
    } else {
        py.detach(|| send(part, EngineLock { engine, gil: None }))
    }
}

/// The lock of an engine, for a thread with or without the GIL.
pub struct EngineLock<'a, 'py, S> {
    engine: &'a Mutex<S>,
    gil: Option<Python<'py>>,
}
impl<S: Sends> EngineLock<'_, '_, S> {
    pub fn with<R>(self, send: impl FnOnce(&mut S) -> PyResult<R>) -> PyResult<R> {
        match self.gil {
            // The GIL is free while this waits.
            Some(py) => with_gil(&mut *lock(py, self.engine)?, send),
            None => send(&mut *self.engine.lock().map_err(poisoned)?),
        }
    }
}

/// Send while this thread has the GIL. The transport lets it go if that takes longer.
fn with_gil<S: Sends, R>(state: &mut S, send: impl FnOnce(&mut S) -> R) -> R {
    state.keep_gil(Some(let_go));
    let result = send(state);
    state.keep_gil(None);
    result
}

/// The thread is attached already, which makes `attach` free.
fn let_go(wait: &mut (dyn FnMut() + Send)) {
    Python::attach(|py| py.detach(wait));
}
