//! The fuzz targets' programs without a fuzzer: where libFuzzer doesn't run, under Miri, and
//! for a quick look. PROGRAMS says how many.
use transport_programs::{receive, send};

fn programs(most: usize) -> impl Iterator<Item = Vec<u8>> {
    let count = std::env::var("PROGRAMS").map_or(if cfg!(miri) { 20 } else { 2000 }, |count| {
        count.parse().unwrap()
    });
    let mut state = 0x9e37_79b9_7f4a_7c15u64;
    let mut random = move || {
        state ^= state << 13;
        state ^= state >> 7;
        state ^= state << 17;
        state as usize
    };
    (0..count).map(move |_| {
        let length = random() % most;
        (0..length).map(|_| (random() >> 11) as u8).collect()
    })
}

#[test]
fn what_arrives_is_what_was_sent() {
    programs(256).for_each(|program| send::run(&program));
}

#[test]
fn the_recorder_keeps_what_came() {
    programs(64).for_each(|program| receive::run(&program));
}
