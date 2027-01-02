//! The sums of AWA.
use super::{
    input::Input,
    library::check_bytes::{self, Sums, add, add_bytewise},
    place::placed,
};

type Kernel = fn(&[u8]) -> Sums;

fn kernels() -> Vec<(&'static str, Kernel)> {
    #[allow(unused_mut)]
    let mut kernels: Vec<(&str, Kernel)> = vec![("bytewise", add_bytewise), ("add", add)];
    #[cfg(target_arch = "x86_64")]
    if std::arch::is_x86_feature_detected!("avx2") {
        // SAFETY: the CPU has AVX2.
        kernels.push(("avx2", |data| unsafe { check_bytes::add_avx2(data) }));
    }
    kernels
}

pub fn run(data: &[u8]) {
    let mut input = Input(data);
    let length = input.length() * if input.byte() == 0 { 4 } else { 1 };
    let places = input.places();
    let bytes = input.bytes(length);
    // As the receivers do it: a modulo after each byte.
    let mut expected = [0_u64; 3];
    for (place, &byte) in bytes.iter().enumerate() {
        expected[0] = (expected[0] + u64::from(byte)) % 255;
        expected[1] = (expected[1] + expected[0]) % 255;
        expected[2] = (expected[2] + u64::from(byte ^ (place % 256) as u8)) % 255;
    }
    for (name, kernel) in kernels() {
        for &place in &places {
            placed(0, place, &bytes, |bytes| {
                let sums = kernel(bytes);
                let sums = [sums.plain, sums.running, sums.placed].map(|sum| sum % 255);
                assert_eq!(sums, expected, "{name} {place:?}");
            });
        }
    }
    let [plain, running, placed] = expected.map(|sum| sum as u8);
    let placed = if placed == b'A' { 0xaa } else { placed };
    assert_eq!(check_bytes::check_bytes(&bytes), [plain, running, placed]);
}
