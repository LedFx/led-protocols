//! What a Hue bridge sends, or anybody else who can write to our port, before and after the
//! session is there.
#![no_main]
use led_protocols::fuzz::hue;
use libfuzzer_sys::fuzz_target;

fuzz_target!(|steps: Vec<hue::Step>| hue::run(&steps));
