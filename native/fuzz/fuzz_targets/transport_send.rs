//! Batches of datagrams over real sockets: what arrives is what was given. See
//! `transport/src/send.rs`.
#![no_main]
libfuzzer_sys::fuzz_target!(|data: &[u8]| {
    transport_programs::send::run(data);
});
