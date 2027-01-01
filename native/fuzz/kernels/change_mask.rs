//! The LEDs that changed between two frames.
use super::{
    input::{Input, Level},
    library::change_mask::{compare, scalar},
    place::{Place, placed},
    refuses,
};

type Kernel = fn(&[f64], &[f64], &mut [bool]) -> usize;

fn kernels() -> Vec<(&'static str, Kernel)> {
    #[allow(unused_mut)]
    let mut kernels: Vec<(&str, Kernel)> = vec![("scalar", scalar), ("compare", compare)];
    #[cfg(target_arch = "x86_64")]
    if std::arch::is_x86_feature_detected!("avx2") {
        // SAFETY: the CPU has AVX2, and the lengths match.
        kernels.push(("avx2", |a, b, m| unsafe {
            super::library::change_mask::avx2(a, b, m)
        }));
    }
    #[cfg(all(test, target_arch = "aarch64"))]
    // SAFETY: every AArch64 has NEON, and the lengths match.
    kernels.push(("neon", |a, b, m| unsafe {
        super::library::change_mask::neon(a, b, m)
    }));
    kernels
}

pub fn run(data: &[u8]) {
    let mut input = Input(data);
    let pixels = input.length();
    let places = input.places();
    let rate = input.byte();
    let before: Vec<f64> = input.levels(pixels * 3);
    // Some levels are others, or the other zero, or the next number.
    let after: Vec<f64> = before
        .iter()
        .map(|&level| match input.byte() {
            roll if roll >= rate => level,
            roll if roll % 3 == 0 => -level,
            roll if roll % 3 == 1 => f64::from_bits(level.to_bits() ^ 1),
            _ => f64::from_f64(1.0),
        })
        .collect();
    let expected: Vec<bool> = (0..pixels)
        .map(|pixel| (pixel * 3..pixel * 3 + 3).any(|i| before[i] != after[i]))
        .collect();
    let count = expected.iter().filter(|&&changed| changed).count();
    for (name, kernel) in kernels() {
        for &place in &places {
            placed(0, place, &before, |before| {
                placed(1, place, &after, |after| {
                    placed(2, place, &vec![pixels % 2 == 0; pixels], |mask| {
                        assert_eq!(kernel(before, after, mask), count, "{name} {place:?}");
                        assert_eq!(mask, expected, "{name} {place:?}");
                    });
                });
            });
        }
    }
    if !rate.is_multiple_of(16) {
        return;
    }
    if let Some((_, short)) = before.split_first() {
        let place = Place::Back;
        placed(0, place, &before, |before| {
            placed(1, place, short, |short| {
                placed(2, place, &vec![false; pixels], |mask| {
                    assert!(refuses(|| _ = compare(before, short, mask)));
                    assert!(refuses(|| _ = compare(short, before, mask)));
                    assert!(refuses(|| _ = compare(before, before, &mut mask[1..])));
                });
            });
        });
    }
}
