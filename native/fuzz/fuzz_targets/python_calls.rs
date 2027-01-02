//! Calls of the whole extension from Python, as python/calls.py reads them from the input.
#![no_main]
use led_protocols::fuzz::embed::Calls;
use libfuzzer_sys::fuzz_target;
use std::sync::OnceLock;

static CALLS: OnceLock<Calls> = OnceLock::new();

fuzz_target!(
    init: {
        CALLS.get_or_init(Calls::start);
    },
    |data: &[u8]| CALLS.get_or_init(Calls::start).run(data)
);
