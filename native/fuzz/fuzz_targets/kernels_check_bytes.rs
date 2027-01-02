#![cfg_attr(fuzzing, no_main)]
//! See `kernels/check_bytes.rs`.
#[path = "../kernels/mod.rs"]
mod kernels;

#[cfg(fuzzing)]
libfuzzer_sys::fuzz_target!(|data: &[u8]| kernels::check_bytes::run(data));

#[cfg(not(fuzzing))]
fn main() {
    kernels::replay(kernels::check_bytes::run);
}

#[test]
fn made_up_inputs() {
    kernels::made_up(kernels::check_bytes::run);
}
