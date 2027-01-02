//! What the targets of the kernels share. Each target has one file here, with a `run` that
//! calls every kernel this processor has, one by one, and compares it with a plain model.
//!
//! The kernels come from the library's own files, so the program needs no Python.
#![allow(dead_code)] // each target uses a part

mod input;
mod library;
mod place;

pub mod change_mask;
pub mod check_bytes;
pub mod color;
pub mod convert;

use std::panic::{self, AssertUnwindSafe};

/// Call `run` for the files and folders in the arguments, or for made-up inputs.
#[cfg(not(fuzzing))]
pub fn replay(run: fn(&[u8])) {
    let paths: Vec<std::path::PathBuf> = std::env::args_os().skip(1).map(Into::into).collect();
    if paths.is_empty() {
        made_up(run);
        return;
    }
    let mut count = 0;
    for path in paths {
        let files = match std::fs::read_dir(&path) {
            Ok(entries) => entries.map(|entry| entry.unwrap().path()).collect(),
            Err(_) => vec![path],
        };
        for file in files {
            run(&std::fs::read(file).unwrap());
            count += 1;
        }
    }
    println!("{count} saved inputs");
}

/// The same inputs each time. The first byte is the length, so all short ones come.
pub fn made_up(run: fn(&[u8])) {
    let count = if cfg!(miri) { 160 } else { 100_000 };
    let mut seed = 0x9e37_79b9_7f4a_7c15_u64;
    let mut random = || {
        seed ^= seed << 13;
        seed ^= seed >> 7;
        seed ^= seed << 17;
        (seed >> 24) as usize
    };
    for i in 0..count {
        let mut data: Vec<u8> = (0..4 + random() % 400).map(|_| random() as u8).collect();
        data[0] = (i % 160) as u8;
        run(&data);
    }
    println!("{count} made-up inputs");
}

/// True if `call` panics. Without the message, and without the end that libFuzzer makes of
/// a panic.
fn refuses(call: impl FnOnce()) -> bool {
    let hook = panic::take_hook();
    panic::set_hook(Box::new(|_| ()));
    let result = panic::catch_unwind(AssertUnwindSafe(call));
    panic::set_hook(hook);
    result.is_err()
}
