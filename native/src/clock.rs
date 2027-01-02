//! The time by which an engine knows what is due.
use pyo3::prelude::*;
use std::time::{Duration, Instant};

/// Gives the time since any one moment.
type TestClock = Box<dyn Fn() -> Duration + Send>;

pub struct Clock {
    start: Instant,
    test: Option<TestClock>,
}
impl Clock {
    pub fn new(test: Option<TestClock>) -> Self {
        let start = Instant::now();
        Self { start, test }
    }

    /// The same in seconds since this clock was made.
    pub fn seconds(&self, now: Instant) -> f64 {
        self.at(now).duration_since(self.start).as_secs_f64()
    }

    /// `now`, or the time of the test. Only good to compare with others of this clock.
    pub fn at(&self, now: Instant) -> Instant {
        match &self.test {
            None => now,
            Some(elapsed) => self.start + elapsed(),
        }
    }
}

/// How long after a packet `service()` sends the next, if it is to be called once in an
/// `interval`. A call that comes a little early would find nothing due, and the next one
/// would be almost two intervals after the packet.
pub fn due_after(interval: Duration) -> Duration {
    interval - interval / 5
}

/// A Python function that gives seconds, as the clock of a test.
pub fn python_clock(read: Py<PyAny>) -> TestClock {
    Box::new(move || {
        let seconds = Python::attach(|py| read.call0(py)?.extract(py));
        Duration::from_secs_f64(seconds.expect("the clock of a test gives seconds"))
    })
}
