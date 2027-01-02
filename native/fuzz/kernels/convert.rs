//! Levels as bytes.
use super::{
    input::{Input, Level as AnyLevel},
    library::convert::{self, Level},
    place::{Place, placed},
    refuses,
};

/// True if a level is NaN.
type Kernel<L> = fn(&[L], &mut [u8]) -> bool;

fn kernels_f32() -> Vec<(&'static str, Kernel<f32>)> {
    #[allow(unused_mut)]
    let mut kernels: Vec<(&str, Kernel<f32>)> = vec![
        ("scalar", convert::scalar_f32),
        ("dispatch", f32::clamp_all),
    ];
    #[cfg(target_arch = "x86_64")]
    {
        use super::library::convert::x86;
        // SAFETY: every x86-64 has SSE2, and the lengths match.
        kernels.push(("sse2", |i, o| unsafe { x86::f32_sse2(i, o) }));
        if std::arch::is_x86_feature_detected!("avx2") {
            // SAFETY: the CPU has AVX2, and the lengths match.
            kernels.push(("avx2", |i, o| unsafe { x86::f32_avx2(i, o) }));
        }
        if x86::avx512_available() {
            // SAFETY: the CPU has what it needs of AVX-512, and the lengths match.
            kernels.push(("avx512", |i, o| unsafe { x86::f32_avx512(i, o) }));
        }
    }
    kernels
}
fn kernels_f64() -> Vec<(&'static str, Kernel<f64>)> {
    #[allow(unused_mut)]
    let mut kernels: Vec<(&str, Kernel<f64>)> = vec![
        ("scalar", convert::scalar_f64),
        ("dispatch", f64::clamp_all),
    ];
    #[cfg(target_arch = "x86_64")]
    {
        use super::library::convert::x86;
        // SAFETY: every x86-64 has SSE2, and the lengths match.
        kernels.push(("sse2", |i, o| unsafe { x86::f64_sse2(i, o) }));
        if std::arch::is_x86_feature_detected!("avx2") {
            // SAFETY: the CPU has AVX2, and the lengths match.
            kernels.push(("avx2", |i, o| unsafe { x86::f64_avx2(i, o) }));
        }
        if x86::avx512_available() {
            // SAFETY: the CPU has what it needs of AVX-512, and the lengths match.
            kernels.push(("avx512", |i, o| unsafe { x86::f64_avx512(i, o) }));
        }
    }
    kernels
}

pub fn run(data: &[u8]) {
    let mut input = Input(data);
    let length = input.length();
    let places = input.places();
    let choice = input.byte();
    if choice % 2 == 0 {
        compare(&kernels_f32(), &input.levels(length), &places);
    } else {
        compare(&kernels_f64(), &input.levels(length), &places);
    }
    if choice >= 240 {
        refuses_other_lengths(&input.levels::<f32>(length));
        refuses_other_lengths(&input.levels::<f64>(length));
    }
}

/// The largest byte that is not above the level, by comparisons alone. NaN gives 0.
fn clamped(level: f64) -> u8 {
    let mut byte = 0;
    for bit in [128, 64, 32, 16, 8, 4, 2, 1] {
        if level >= f64::from(byte + bit) {
            byte += bit;
        }
    }
    byte
}

fn compare<L: AnyLevel>(kernels: &[(&str, Kernel<L>)], levels: &[L], places: &[Place]) {
    let nan = levels.iter().any(|&level| level.into().is_nan());
    let expected: Vec<u8> = levels.iter().map(|&level| clamped(level.into())).collect();
    for (name, kernel) in kernels {
        for &place in places {
            placed(0, place, levels, |levels| {
                placed(1, place, &vec![93; levels.len()], |bytes| {
                    assert_eq!(kernel(levels, bytes), nan, "{name} {place:?}");
                    assert_eq!(bytes, expected, "{name} {place:?}");
                });
            });
        }
    }
}

fn refuses_other_lengths<L: AnyLevel + Level>(levels: &[L]) {
    placed(0, Place::Back, levels, |levels| {
        placed(1, Place::Back, &vec![0; levels.len() + 1], |bytes| {
            assert!(refuses(|| _ = L::clamp_all(levels, bytes)));
            if !levels.is_empty() {
                assert!(refuses(|| _ = L::clamp_all(levels, &mut bytes[2..])));
            }
        });
    });
}
