//! When a call that waits gives up.
use std::time::{Duration, Instant};

/// How long a frame waits for the OS to take its datagrams.
const FRAME_TIMEOUT: Duration = Duration::from_millis(200);

/// When to give up. The time of a frame begins when the OS doesn't take a datagram: most
/// frames go out without that, and then nobody has to read the clock. Time that is over ends
/// nothing by itself, as the program or the computer may have stood still: what is left is
/// tried once more, and only if the OS refuses that too does the call give up.
///
/// `Instant` counts the sleep of a computer on Windows (QueryPerformanceCounter), but not on
/// Linux (CLOCK_MONOTONIC) and macOS (CLOCK_UPTIME_RAW).
pub struct Deadline {
    time: Duration,
    end: Option<Instant>,
}
impl Deadline {
    pub fn of_frame() -> Self {
        Self::of_waiting(FRAME_TIMEOUT)
    }
    /// So long after the call first has to wait.
    pub fn of_waiting(time: Duration) -> Self {
        Self { time, end: None }
    }
    /// At this moment, whatever happens before.
    pub fn at(end: Instant) -> Self {
        Self {
            time: Duration::ZERO,
            end: Some(end),
        }
    }
    /// Its end, which is set now if the time hasn't begun yet.
    pub fn end(&mut self, now: impl Fn() -> Instant) -> Instant {
        *self.end.get_or_insert_with(|| {
            let now = now();
            now.checked_add(self.time).unwrap_or(now)
        })
    }
    pub fn is_over(&self, now: impl Fn() -> Instant) -> bool {
        self.end.is_some_and(|end| now() >= end)
    }
}
