#![cfg_attr(fuzzing, no_main)]
//! See `kernels/color.rs`.
#[path = "../kernels/mod.rs"]
mod kernels;

#[cfg(fuzzing)]
libfuzzer_sys::fuzz_target!(|data: &[u8]| kernels::color::run(data));

#[cfg(not(fuzzing))]
fn main() {
    kernels::replay(kernels::color::run);
}

#[test]
fn made_up_inputs() {
    kernels::made_up(kernels::color::run);
}
