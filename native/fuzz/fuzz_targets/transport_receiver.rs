//! The recorder keeps what was sent to it. See `transport/src/receive.rs`.
#![no_main]
libfuzzer_sys::fuzz_target!(|data: &[u8]| transport_programs::receive::run(data));
