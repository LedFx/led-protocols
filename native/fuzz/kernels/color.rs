//! The color order and the white of bytes and of floats.
use super::{
    input::{Input, Level},
    library::color::{self, Color, White},
    place::{Place, placed},
    refuses,
};
use std::fmt::Debug;

type Kernel<T> = fn(&[T], &mut [T], [usize; 3], White);

fn kernels_u8() -> Vec<(&'static str, Kernel<u8>)> {
    #[allow(unused_mut)]
    let mut kernels: Vec<(&str, Kernel<u8>)> = vec![
        ("scalar", color::scalar_u8),
        ("apply", |input, output, order, white| {
            Color { order, white }.apply(input, output);
        }),
    ];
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
const WHITES: [&str; 4] = ["None", "Zero", "Brighter", "Accurate"];

pub fn run(data: &[u8]) {
    let mut input = Input(data);
    let pixels = input.length();
    let places = input.places();
    let choice = usize::from(input.byte());
    let (order, white) = (ORDERS[choice % 6], WHITES[choice / 6 % 4]);
    match input.byte() % 4 {
        0 => compare(
            &kernels_f32(),
            &places,
            (order, white),
            &without_nan(input.levels(pixels * 3)),
            |a, b| a - b,
        ),
        1 => compare(
            &kernels_f64(),
            &places,
            (order, white),
            &without_nan(input.levels(pixels * 3)),
            |a, b| a - b,
        ),
        _ => {
            let bytes = input.bytes(pixels * 3);
            let colors = (order, white);
            compare(&kernels_u8(), &places, colors, &bytes, |a, b| a - b);
            if choice >= 250 {
                refuses_other_lengths(Color::new(order, white).unwrap(), &bytes);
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
    (order, white): (&str, &str),
    input: &[T],
    less: fn(T, T) -> T,
) {
    let mut expected = Vec::new();
    for led in input.as_chunks::<3>().0 {
        let mut lowest = led[0];
        for &level in led {
            if level < lowest {
                lowest = level;
            }
        }
        for letter in order.chars() {
            let level = led["RGB".find(letter).unwrap()];
            expected.push(if white == "Accurate" {
                less(level, lowest)
            } else {
                level
            });
        }
        match white {
            "None" => {}
            "Zero" => expected.push(T::default()),
            _ => expected.push(lowest),
        }
    }
    let color = Color::new(order, white).unwrap();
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
                            "{name} {place:?} {order} {white}: {a:?} is not {b:?} at {i}"
                        );
                    }
                });
            });
        }
    }
}

/// The kernels write without a look at the length, so `apply` must look, in every build.
fn refuses_other_lengths(color: Color, input: &[u8]) {
    let count = input.len() / 3 * color.channels();
    for other in [count + 1, count + 3, count.wrapping_sub(1), count / 2, 0] {
        if other == count || other > count + 3 {
            continue;
        }
        placed(0, Place::Back, input, |input| {
            placed(1, Place::Back, &vec![0; other], |output| {
                assert!(refuses(|| color.apply(input, output)), "{count} {other}");
            });
        });
    }
    placed(1, Place::Back, &vec![0; count], |output| {
        let mut longer = input.to_vec();
        longer.push(0);
        assert!(refuses(|| color.apply(&longer, output)));
    });
}
