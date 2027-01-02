//! The color order and the white of bytes and of floats.
use super::{
    input::{Input, Level},
    library::color::{self, Color, White},
    place::{Place, placed},
    refuses,
};
use std::fmt::Debug;

type Kernel<T> = fn(&[T], &mut [T], [usize; 3], White);

fn apply(input: &[u8], output: &mut [u8], order: [usize; 3], white: White) {
    Color { order, white }.apply(input, output);
}

fn kernels_u8() -> Vec<(&'static str, Kernel<u8>)> {
    #[allow(unused_mut)]
    let mut kernels: Vec<(&str, Kernel<u8>)> = vec![("scalar", color::scalar_u8), ("apply", apply)];
    #[cfg(target_arch = "x86_64")]
    if is_x86_feature_detected!("ssse3") {
        // SAFETY: the CPU has SSSE3, and the output has room for each LED.
        kernels.push(("ssse3", |i, o, order, white| unsafe {
            color::ssse3_u8(i, o, order, white);
        }));
    }
    #[cfg(all(target_arch = "aarch64", any(test, target_os = "linux")))]
    // SAFETY: every AArch64 has NEON, and the output has room for each LED.
    kernels.push(("neon", |i, o, order, white| unsafe {
        color::neon_u8(i, o, order, white);
    }));
    kernels
}
fn kernels_f32() -> Vec<(&'static str, Kernel<f32>)> {
    #[allow(unused_mut)]
    let mut kernels: Vec<(&str, Kernel<f32>)> =
        vec![("scalar", color::scalar_f32), ("dispatch", color::f32)];
    #[cfg(all(test, target_arch = "x86_64"))]
    // SAFETY: every x86-64 has SSE2, and the output has room for each LED.
    kernels.push(("sse", |i, o, order, white| unsafe {
        color::sse_f32(i, o, order, white);
    }));
    #[cfg(all(target_arch = "aarch64", any(test, target_os = "linux")))]
    // SAFETY: every AArch64 has NEON, and the output has room for each LED.
    kernels.push(("neon", |i, o, order, white| unsafe {
        color::neon_f32(i, o, order, white);
    }));
    kernels
}
fn kernels_f64() -> Vec<(&'static str, Kernel<f64>)> {
    #[allow(unused_mut)]
    let mut kernels: Vec<(&str, Kernel<f64>)> =
        vec![("scalar", color::scalar_f64), ("dispatch", color::f64)];
    #[cfg(all(test, target_arch = "x86_64"))]
    if is_x86_feature_detected!("avx2") {
        // SAFETY: the CPU has AVX2, and the output has room for each LED.
        kernels.push(("avx2", |i, o, order, white| unsafe {
            color::avx_f64(i, o, order, white);
        }));
    }
    #[cfg(all(target_arch = "aarch64", any(test, target_os = "linux")))]
    // SAFETY: every AArch64 has NEON, and the output has room for each LED.
    kernels.push(("neon", |i, o, order, white| unsafe {
        color::neon_f64(i, o, order, white);
    }));
    kernels
}

const ORDERS: [&str; 6] = ["RGB", "RBG", "GRB", "GBR", "BRG", "BGR"];
/// The last one is in the frame, and only `apply` takes it.
const WHITES: [Option<&str>; 5] = [
    None,
    Some("zero"),
    Some("brighter"),
    Some("accurate"),
    Some("given"),
];

pub fn run(data: &[u8]) {
    let mut input = Input(data);
    let pixels = input.length();
    let places = input.places();
    let choice = usize::from(input.byte());
    let (order, kind) = (ORDERS[choice % 6], input.byte() % 4);
    let whites = if kind < 2 { &WHITES[..4] } else { &WHITES };
    let colors = (order, whites[choice / 6 % whites.len()]);
    let color = Color::new(colors.0, colors.1).unwrap();
    let levels = pixels * color.given_channels();
    // The kernels write without a look at the length, so what calls them must look, in every
    // build.
    let wrong = choice >= 250;
    match kind {
        0 => {
            let levels = without_nan(input.levels(levels));
            compare(&kernels_f32(), &places, colors, &levels, |a, b| a - b);
            if wrong {
                refuses_other_lengths(color::f32, color, &levels);
            }
        }
        1 => {
            let levels = without_nan(input.levels(levels));
            compare(&kernels_f64(), &places, colors, &levels, |a, b| a - b);
            if wrong {
                refuses_other_lengths(color::f64, color, &levels);
            }
        }
        _ => {
            let bytes = input.bytes(levels);
            let mut kernels = kernels_u8();
            if color.white == White::Given {
                kernels.retain(|(name, _)| ["apply", "ssse3"].contains(name));
            }
            compare(&kernels, &places, colors, &bytes, |a, b| a - b);
            if wrong {
                refuses_other_lengths(apply, color, &bytes);
            }
        }
    }
}

/// The kernels differ in the lowest of three levels if one is NaN, and no caller has any.
fn without_nan<L: Level>(mut levels: Vec<L>) -> Vec<L> {
    for level in &mut levels {
        if (*level).into().is_nan() {
            *level = L::from_f64(7.5);
        }
    }
    levels
}

fn compare<T: Copy + Default + PartialOrd + Debug>(
    kernels: &[(&str, Kernel<T>)],
    places: &[Place],
    (order, white): (&str, Option<&str>),
    input: &[T],
    less: fn(T, T) -> T,
) {
    let color = Color::new(order, white).unwrap();
    let mut expected = Vec::new();
    for led in input.chunks_exact(color.given_channels()) {
        let mut lowest = led[0];
        for &level in &led[..3] {
            if level < lowest {
                lowest = level;
            }
        }
        for letter in order.chars() {
            let level = led["RGB".find(letter).unwrap()];
            expected.push(if white == Some("accurate") {
                less(level, lowest)
            } else {
                level
            });
        }
        match white {
            None => {}
            Some("zero") => expected.push(T::default()),
            Some("given") => expected.push(led[3]),
            _ => expected.push(lowest),
        }
    }
    let blank = vec![T::default(); expected.len()];
    for (name, kernel) in kernels {
        for &place in places {
            placed(0, place, input, |input| {
                placed(1, place, &blank, |output| {
                    kernel(input, output, color.order, color.white);
                    for (i, (a, b)) in output.iter().zip(&expected).enumerate() {
                        // Infinity less infinity is NaN, which is not itself.
                        let both_nan = a.partial_cmp(a).or(b.partial_cmp(b)).is_none();
                        assert!(
                            a == b || both_nan,
                            "{name} {place:?} {order} {white:?}: {a:?} is not {b:?} at {i}"
                        );
                    }
                });
            });
        }
    }
}

fn refuses_other_lengths<T: Copy + Default>(kernel: Kernel<T>, color: Color, input: &[T]) {
    let Color { order, white } = color;
    let count = input.len() / color.given_channels() * color.channels();
    for other in [count + 1, count + 3, count.wrapping_sub(1), count / 2, 0] {
        if other == count || other > count + 3 {
            continue;
        }
        placed(0, Place::Back, input, |input| {
            placed(1, Place::Back, &vec![T::default(); other], |output| {
                let call = || kernel(input, output, order, white);
                assert!(refuses(call), "{count} {other}");
            });
        });
    }
    placed(1, Place::Back, &vec![T::default(); count], |output| {
        let mut longer = input.to_vec();
        longer.push(T::default());
        assert!(refuses(|| kernel(&longer, output, order, white)));
    });
}
