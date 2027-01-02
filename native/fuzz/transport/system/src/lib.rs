//! `libc` for the transport's fuzzer: the real one, but the calls that take pointers are
//! first looked at here. On Linux they read each pointer in Rust, as the kernel would, so
//! that AddressSanitizer and Miri see a wrong one. The kernel itself would only return
//! EFAULT, or send what lies there. A program can also have them fail, or take only a part
//! of a batch, which loopback never does.
#![allow(clippy::missing_safety_doc)] // as in libc
#![allow(clippy::unnecessary_cast)] // the types of some fields differ between C libraries
pub use libc::*;

pub mod plan;

#[cfg(target_os = "linux")]
mod linux;
#[cfg(target_os = "linux")]
pub use linux::{getsockopt, poll, recvmmsg, recvmsg, sendmmsg, setsockopt};
