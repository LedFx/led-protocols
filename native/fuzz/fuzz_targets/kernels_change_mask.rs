#![cfg_attr(fuzzing, no_main)]
//! See `kernels/change_mask.rs`.
#[path = "../kernels/mod.rs"]
mod kernels;

#[cfg(fuzzing)]
libfuzzer_sys::fuzz_target!(|data: &[u8]| kernels::change_mask::run(data));

#[cfg(not(fuzzing))]
fn main() {
    kernels::replay(kernels::change_mask::run);
}

#[test]
fn made_up_inputs() {
    kernels::made_up(kernels::change_mask::run);
}
