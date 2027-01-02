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
    programs(256).for_each(|program| {
        send::run(&program);
    });
}

/// The receiver's port is closed, and then Linux gives it to the transport. It does so once in
/// 28,000 times, and the fuzzer took the datagrams that came back for answers that nobody gave.
#[test]
#[cfg(all(target_os = "linux", not(miri)))]
fn a_transport_that_is_connected_to_itself_reads_its_own_datagrams() {
    assert!(send::run(
        b"\x14\xfe\x7f\xff\xff\x0a\xa0\x14\x14\x14\x14\x14\x14\xa0\x14\x14\x14\x14\x14\x14\x14\
        \x14\x14\x14\x14\x14\x14\x14\x14\x4a\x14\x14\x14\x14\x14\x14\x14\x14\x14\x4a\xb4\x0a",
    ));
}

#[test]
fn the_recorder_keeps_what_came() {
    programs(64).for_each(|program| receive::run(&program));
}
