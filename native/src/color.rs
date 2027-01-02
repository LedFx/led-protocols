//! The color order and the white LEDs of a light, for every sender that has them.
//! The arithmetic keeps the precision of its input: it never makes bytes of floats.

/// Where the level of the white LEDs comes from.
#[derive(Clone, Copy, Debug, PartialEq)]
pub enum White {
    /// The light has none: three channels for each LED.
    None,
    /// A fourth channel that stays dark.
    Zero,
    /// The least of red, green and blue, besides the three as they are.
    Brighter,
    /// The least of red, green and blue, taken out of the three.
    Accurate,
    /// A frame has it: four channels for each LED.
    Given,
}

/// The order of a light's color channels, and its white LEDs.
#[derive(Clone, Copy, Debug, PartialEq)]
pub struct Color {
    pub order: [usize; 3],
    pub white: White,
}
impl Color {
    /// Red, green and blue as they come.
    pub const RGB: Self = Self {
        order: [0, 1, 2],
        white: White::None,
    };
    pub fn new(order: &str, white: Option<&str>) -> Result<Self, &'static str> {
        let order = match order {
            "RGB" => [0, 1, 2],
            "RBG" => [0, 2, 1],
            "GRB" => [1, 0, 2],
            "GBR" => [1, 2, 0],
            "BRG" => [2, 0, 1],
            "BGR" => [2, 1, 0],
            _ => return Err("invalid color order"),
        };
        let white = match white {
            None => White::None,
            Some("zero") => White::Zero,
            Some("brighter") => White::Brighter,
            Some("accurate") => White::Accurate,
            Some("given") => White::Given,
            _ => return Err("invalid white mode"),
        };
        Ok(Self { order, white })
    }
    /// How many channels an LED has in a frame.
    pub fn given_channels(self) -> usize {
        if self.white == White::Given { 4 } else { 3 }
    }
    /// Whether a frame goes out as it is.
    pub fn keeps_frame(self) -> bool {
        self.order == Self::RGB.order && matches!(self.white, White::None | White::Given)
    }
    /// How many channels an LED has.
    pub fn channels(self) -> usize {
        if self.white == White::None { 3 } else { 4 }
    }
    /// How many bytes go out for `count` channels of a frame.
    pub fn sent_count(self, count: usize) -> Result<usize, &'static str> {
        if self.keeps_frame() {
            return Ok(count);
        }
        let given = self.given_channels();
        if !count.is_multiple_of(given) {
            return Err("a color order or white LEDs need three channels for each LED");
        }
        (count / given)
            .checked_mul(self.channels())
            .ok_or("too many channels")
    }
    /// Levels that are bytes already, in this order and with this white. Panics unless
    /// `output` has the channels of exactly the LEDs in `input`.
    pub fn apply(self, input: &[u8], output: &mut [u8]) {
        if self.white == White::Given {
            assert!(input.len().is_multiple_of(4));
            assert_eq!(input.len(), output.len());
            return given_u8(input, output, self.order);
        }
        u8(input, output, self.order, self.white);
    }
}

/// How many levels the kernels below make of `levels` in red, green and blue. They write so
/// many without a look at the output, and can't take a white that is given.
fn made_of(levels: usize, white: White) -> Option<usize> {
    let width = match white {
        White::None => 3,
        White::Zero | White::Brighter | White::Accurate => 4,
        White::Given => return None,
    };
    levels.is_multiple_of(3).then(|| levels / 3 * width)
}

macro_rules! scalar {
    ($name:ident,$ty:ty) => {
        pub(crate) fn $name(input: &[$ty], output: &mut [$ty], order: [usize; 3], white: White) {
            let width = if white == White::None { 3 } else { 4 };
            for (rgb, out) in input.chunks_exact(3).zip(output.chunks_exact_mut(width)) {
                let w = rgb[0].min(rgb[1]).min(rgb[2]);
                for j in 0..3 {
                    out[j] = if white == White::Accurate {
                        rgb[order[j]] - w
                    } else {
                        rgb[order[j]]
                    };
                }
                if width == 4 {
                    out[3] = if white == White::Zero { 0.0 } else { w };
                }
            }
        }
    };
}
scalar!(scalar_f32, f32);
scalar!(scalar_f64, f64);

/// Like `u8`, for levels that are not bytes yet.
pub(crate) fn f32(input: &[f32], output: &mut [f32], order: [usize; 3], white: White) {
    assert_eq!(Some(output.len()), made_of(input.len(), white));
    // Native Linux ARM measurements win for white modes. Mac's compiler wins
    // the large cases; retain its block-SIMD route instead of a size heuristic.
    #[cfg(all(target_arch = "aarch64", target_os = "linux"))]
    if white != White::None && std::arch::is_aarch64_feature_detected!("neon") {
        // SAFETY: checked feature and lengths; whole blocks, and a scalar tail.
        unsafe {
            return neon_f32(input, output, order, white);
        }
    }
    scalar_f32(input, output, order, white)
}
/// Like `u8`, for levels that are not bytes yet.
pub(crate) fn f64(input: &[f64], output: &mut [f64], order: [usize; 3], white: White) {
    assert_eq!(Some(output.len()), made_of(input.len(), white));
    #[cfg(all(target_arch = "aarch64", target_os = "linux"))]
    if matches!(white, White::Brighter | White::Accurate)
        && std::arch::is_aarch64_feature_detected!("neon")
    {
        // SAFETY: checked feature and lengths; whole blocks, and a scalar tail.
        unsafe {
            return neon_f64(input, output, order, white);
        }
    }
    scalar_f64(input, output, order, white)
}

/// # Safety
/// The CPU has the feature, and `output` the channels of exactly the LEDs in `input`.
#[cfg(all(test, target_arch = "x86_64"))]
#[target_feature(enable = "sse2")]
pub(crate) unsafe fn sse_f32(input: &[f32], output: &mut [f32], order: [usize; 3], white: White) {
    use std::arch::x86_64::*;
    let width = if white == White::None { 3 } else { 4 };
    let pixels = input.len() / 3;
    // SAFETY: a load reads one level more than its LED has, and a store of three channels
    // writes one more. Both are of the next LED, as the last one is left to scalar code.
    unsafe {
        let mask = _mm_castsi128_ps(_mm_set_epi32(0, -1, -1, -1));
        for p in 0..pixels.saturating_sub(1) {
            let rgb = _mm_loadu_ps(input.as_ptr().add(p * 3));
            let w = _mm_min_ps(
                _mm_min_ps(
                    _mm_shuffle_ps::<0>(rgb, rgb),
                    _mm_shuffle_ps::<0x55>(rgb, rgb),
                ),
                _mm_shuffle_ps::<0xaa>(rgb, rgb),
            );
            let v = if white == White::Accurate {
                _mm_sub_ps(rgb, w)
            } else {
                rgb
            };
            let v = match order {
                [0, 1, 2] => v,
                [0, 2, 1] => _mm_shuffle_ps::<0xd8>(v, v),
                [1, 0, 2] => _mm_shuffle_ps::<0xe1>(v, v),
                [1, 2, 0] => _mm_shuffle_ps::<0xc9>(v, v),
                [2, 0, 1] => _mm_shuffle_ps::<0xd2>(v, v),
                _ => _mm_shuffle_ps::<0xc6>(v, v),
            };
            let w = if white == White::Zero {
                _mm_setzero_ps()
            } else {
                w
            };
            _mm_storeu_ps(
                output.as_mut_ptr().add(p * width),
                _mm_or_ps(_mm_and_ps(mask, v), _mm_andnot_ps(mask, w)),
            );
        }
    }
    let tail = pixels.saturating_sub(1);
    scalar_f32(
        &input[tail * 3..],
        &mut output[tail * width..],
        order,
        white,
    );
}
/// # Safety
/// The CPU has the feature, and `output` the channels of exactly the LEDs in `input`.
#[cfg(all(test, target_arch = "x86_64"))]
#[target_feature(enable = "avx2")]
pub(crate) unsafe fn avx_f64(input: &[f64], output: &mut [f64], order: [usize; 3], white: White) {
    use std::arch::x86_64::*;
    let width = if white == White::None { 3 } else { 4 };
    let pixels = input.len() / 3;
    // SAFETY: as in `sse_f32`.
    unsafe {
        for p in 0..pixels.saturating_sub(1) {
            let rgb = _mm256_loadu_pd(input.as_ptr().add(p * 3));
            let w = _mm256_min_pd(
                _mm256_min_pd(
                    _mm256_permute4x64_pd::<0>(rgb),
                    _mm256_permute4x64_pd::<0x55>(rgb),
                ),
                _mm256_permute4x64_pd::<0xaa>(rgb),
            );
            let v = if white == White::Accurate {
                _mm256_sub_pd(rgb, w)
            } else {
                rgb
            };
            let v = match order {
                [0, 1, 2] => v,
                [0, 2, 1] => _mm256_permute4x64_pd::<0xd8>(v),
                [1, 0, 2] => _mm256_permute4x64_pd::<0xe1>(v),
                [1, 2, 0] => _mm256_permute4x64_pd::<0xc9>(v),
                [2, 0, 1] => _mm256_permute4x64_pd::<0xd2>(v),
                _ => _mm256_permute4x64_pd::<0xc6>(v),
            };
            let w = if white == White::Zero {
                _mm256_setzero_pd()
            } else {
                w
            };
            _mm256_storeu_pd(
                output.as_mut_ptr().add(p * width),
                _mm256_blend_pd::<8>(v, w),
            );
        }
    }
    let tail = pixels.saturating_sub(1);
    scalar_f64(
        &input[tail * 3..],
        &mut output[tail * width..],
        order,
        white,
    );
}

/// # Safety
/// The CPU has the feature, and `output` the channels of exactly the LEDs in `input`.
#[cfg(all(target_arch = "aarch64", any(test, target_os = "linux")))]
#[target_feature(enable = "neon")]
pub(crate) unsafe fn neon_f32(input: &[f32], output: &mut [f32], order: [usize; 3], white: White) {
    use std::arch::aarch64::*;
    let width = if white == White::None { 3 } else { 4 };
    let blocks = input.len() / 12;
    // SAFETY: each block has four LEDs, all of them within both slices.
    unsafe {
        for block in 0..blocks {
            let rgb = vld3q_f32(input.as_ptr().add(block * 12));
            let w = vminq_f32(vminq_f32(rgb.0, rgb.1), rgb.2);
            let channels = [rgb.0, rgb.1, rgb.2];
            let mut a = channels[order[0]];
            let mut b = channels[order[1]];
            let mut c = channels[order[2]];
            if white == White::Accurate {
                a = vsubq_f32(a, w);
                b = vsubq_f32(b, w);
                c = vsubq_f32(c, w);
            }
            if width == 3 {
                vst3q_f32(output.as_mut_ptr().add(block * 12), float32x4x3_t(a, b, c));
            } else {
                vst4q_f32(
                    output.as_mut_ptr().add(block * 16),
                    float32x4x4_t(
                        a,
                        b,
                        c,
                        if white == White::Zero {
                            vdupq_n_f32(0.0)
                        } else {
                            w
                        },
                    ),
                );
            }
        }
    }
    scalar_f32(
        &input[blocks * 12..],
        &mut output[blocks * 4 * width..],
        order,
        white,
    );
}
/// # Safety
/// The CPU has the feature, and `output` the channels of exactly the LEDs in `input`.
#[cfg(all(target_arch = "aarch64", any(test, target_os = "linux")))]
#[target_feature(enable = "neon")]
pub(crate) unsafe fn neon_f64(input: &[f64], output: &mut [f64], order: [usize; 3], white: White) {
    use std::arch::aarch64::*;
    let width = if white == White::None { 3 } else { 4 };
    let blocks = input.len() / 6;
    // SAFETY: each block has two LEDs, all of them within both slices.
    unsafe {
        for block in 0..blocks {
            let rgb = vld3q_f64(input.as_ptr().add(block * 6));
            let w = vminq_f64(vminq_f64(rgb.0, rgb.1), rgb.2);
            let channels = [rgb.0, rgb.1, rgb.2];
            let mut a = channels[order[0]];
            let mut b = channels[order[1]];
            let mut c = channels[order[2]];
            if white == White::Accurate {
                a = vsubq_f64(a, w);
                b = vsubq_f64(b, w);
                c = vsubq_f64(c, w);
            }
            if width == 3 {
                vst3q_f64(output.as_mut_ptr().add(block * 6), float64x2x3_t(a, b, c));
            } else {
                vst4q_f64(
                    output.as_mut_ptr().add(block * 8),
                    float64x2x4_t(
                        a,
                        b,
                        c,
                        if white == White::Zero {
                            vdupq_n_f64(0.0)
                        } else {
                            w
                        },
                    ),
                );
            }
        }
    }
    scalar_f64(
        &input[blocks * 6..],
        &mut output[blocks * 2 * width..],
        order,
        white,
    );
}

pub(crate) fn scalar_u8(input: &[u8], output: &mut [u8], order: [usize; 3], white: White) {
    let width = if white == White::None { 3 } else { 4 };
    for (rgb, out) in input
        .as_chunks::<3>()
        .0
        .iter()
        .zip(output.chunks_exact_mut(width))
    {
        let w = rgb[0].min(rgb[1]).min(rgb[2]);
        for j in 0..3 {
            out[j] = if white == White::Accurate {
                rgb[order[j]] - w
            } else {
                rgb[order[j]]
            };
        }
        if width == 4 {
            out[3] = if white == White::Zero { 0 } else { w };
        }
    }
}
/// Put the colors of LEDs with four channels in order, and leave their white.
fn given_u8(input: &[u8], output: &mut [u8], order: [usize; 3]) {
    let leds = input.as_chunks::<4>().0;
    for (led, out) in leds.iter().zip(output.as_chunks_mut::<4>().0) {
        *out = [led[order[0]], led[order[1]], led[order[2]], led[3]];
    }
}
/// Put the colors of LEDs in order, and add their white. Panics unless `output` has the
/// channels of exactly the LEDs in `input`, and for a white that is given.
fn u8(input: &[u8], output: &mut [u8], order: [usize; 3], white: White) {
    assert_eq!(Some(output.len()), made_of(input.len(), white));
    if order == [0, 1, 2] && white == White::None {
        output.copy_from_slice(input);
        return;
    }
    #[cfg(target_arch = "x86_64")]
    if is_x86_feature_detected!("ssse3") {
        // SAFETY: checked feature and lengths; bounded loads
        // and stores in kernel leave the short tail to the portable path.
        unsafe {
            return ssse3_u8(input, output, order, white);
        }
    }
    #[cfg(all(target_arch = "aarch64", target_os = "linux"))]
    if white != White::None && std::arch::is_aarch64_feature_detected!("neon") {
        // SAFETY: checked feature and lengths; whole blocks, and a scalar tail.
        unsafe {
            return neon_u8(input, output, order, white);
        }
    }
    scalar_u8(input, output, order, white)
}

#[cfg(target_arch = "x86_64")]
const NONE: u8 = White::None as u8;
#[cfg(target_arch = "x86_64")]
const ZERO: u8 = White::Zero as u8;
#[cfg(target_arch = "x86_64")]
const BRIGHTER: u8 = White::Brighter as u8;
#[cfg(target_arch = "x86_64")]
const ACCURATE: u8 = White::Accurate as u8;

/// # Safety
/// The CPU has the feature, and `output` the channels of exactly the LEDs in `input`.
#[cfg(target_arch = "x86_64")]
#[target_feature(enable = "ssse3")]
pub(crate) unsafe fn ssse3_u8(input: &[u8], output: &mut [u8], order: [usize; 3], white: White) {
    // A loop for each, without a look at the white for every block.
    // SAFETY: the caller's guarantees are those of the loops.
    unsafe {
        match white {
            White::None => ssse3_blocks::<NONE>(input, output, order, white),
            White::Zero => ssse3_blocks::<ZERO>(input, output, order, white),
            White::Brighter => ssse3_blocks::<BRIGHTER>(input, output, order, white),
            White::Accurate => ssse3_blocks::<ACCURATE>(input, output, order, white),
            White::Given => given_u8(input, output, order),
        }
    }
}
/// `WHITE` is `white`, for the compiler.
///
/// # Safety
/// As for `ssse3_u8`.
#[cfg(target_arch = "x86_64")]
#[target_feature(enable = "ssse3")]
unsafe fn ssse3_blocks<const WHITE: u8>(
    input: &[u8],
    output: &mut [u8],
    order: [usize; 3],
    white: White,
) {
    use std::arch::x86_64::*;
    let width = if WHITE == NONE { 3 } else { 4 };
    let pixels = input.len() / 3;
    // Each 16-byte load covers 12 consumed bytes and four safe lookahead bytes.
    // RGB-only stores similarly overlap four bytes overwritten by the next block/tail.
    let blocks = pixels.saturating_sub(2) / 4;
    // SAFETY: after each block at least two LEDs are left, so six bytes of both slices.
    unsafe {
        let mut indices = [-1i8; 16];
        for p in 0..4 {
            for j in 0..3 {
                indices[p * 4 + j] = (p * 3 + order[j]) as i8;
            }
        }
        let shuffle = _mm_loadu_si128(indices.as_ptr().cast());
        let to_colors = _mm_setr_epi8(0, 0, 0, -1, 4, 4, 4, -1, 8, 8, 8, -1, 12, 12, 12, -1);
        let compact = _mm_setr_epi8(0, 1, 2, 4, 5, 6, 8, 9, 10, 12, 13, 14, -1, -1, -1, -1);
        for block in 0..blocks {
            let rgb = _mm_shuffle_epi8(
                _mm_loadu_si128(input.as_ptr().add(block * 12).cast()),
                shuffle,
            );
            // The lowest of the three, in the first byte of its LED.
            let lowest = _mm_min_epu8(
                _mm_min_epu8(rgb, _mm_srli_epi32::<8>(rgb)),
                _mm_srli_epi32::<16>(rgb),
            );
            let own = _mm_slli_epi32::<24>(lowest);
            let v = match WHITE {
                NONE => _mm_shuffle_epi8(rgb, compact),
                // The shuffle left a zero after the colors.
                ZERO => rgb,
                BRIGHTER => _mm_or_si128(rgb, own),
                _ => _mm_or_si128(_mm_sub_epi8(rgb, _mm_shuffle_epi8(lowest, to_colors)), own),
            };
            _mm_storeu_si128(output.as_mut_ptr().add(block * 4 * width).cast(), v);
        }
    }
    scalar_u8(
        &input[blocks * 12..],
        &mut output[blocks * 4 * width..],
        order,
        white,
    );
}
/// # Safety
/// The CPU has the feature, and `output` the channels of exactly the LEDs in `input`.
#[cfg(all(target_arch = "aarch64", any(test, target_os = "linux")))]
#[target_feature(enable = "neon")]
pub(crate) unsafe fn neon_u8(input: &[u8], output: &mut [u8], order: [usize; 3], white: White) {
    use std::arch::aarch64::*;
    let width = if white == White::None { 3 } else { 4 };
    let blocks = input.len() / 48;
    // SAFETY: each block has 16 LEDs, all of them within both slices.
    unsafe {
        for block in 0..blocks {
            let rgb = vld3q_u8(input.as_ptr().add(block * 48));
            let w = vminq_u8(vminq_u8(rgb.0, rgb.1), rgb.2);
            let channels = [rgb.0, rgb.1, rgb.2];
            let mut a = channels[order[0]];
            let mut b = channels[order[1]];
            let mut c = channels[order[2]];
            if white == White::Accurate {
                a = vsubq_u8(a, w);
                b = vsubq_u8(b, w);
                c = vsubq_u8(c, w);
            }
            if width == 3 {
                vst3q_u8(output.as_mut_ptr().add(block * 48), uint8x16x3_t(a, b, c));
            } else {
                vst4q_u8(
                    output.as_mut_ptr().add(block * 64),
                    uint8x16x4_t(
                        a,
                        b,
                        c,
                        if white == White::Zero {
                            vdupq_n_u8(0)
                        } else {
                            w
                        },
                    ),
                );
            }
        }
    }
    scalar_u8(
        &input[blocks * 48..],
        &mut output[blocks * 16 * width..],
        order,
        white,
    );
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::{hint::black_box, time::Instant};
    fn candidate_f32(input: &[f32], output: &mut [f32], order: [usize; 3], white: White) {
        #[cfg(target_arch = "x86_64")]
        unsafe {
            return sse_f32(input, output, order, white);
        }
        #[cfg(target_arch = "aarch64")]
        unsafe {
            return neon_f32(input, output, order, white);
        }
        #[allow(unreachable_code)]
        scalar_f32(input, output, order, white)
    }
    fn candidate_f64(input: &[f64], output: &mut [f64], order: [usize; 3], white: White) {
        #[cfg(target_arch = "x86_64")]
        if is_x86_feature_detected!("avx2") {
            unsafe {
                return avx_f64(input, output, order, white);
            }
        }
        #[cfg(target_arch = "aarch64")]
        unsafe {
            return neon_f64(input, output, order, white);
        }
        #[allow(unreachable_code)]
        scalar_f64(input, output, order, white)
    }
    fn candidate_u8(input: &[u8], output: &mut [u8], order: [usize; 3], white: White) {
        #[cfg(target_arch = "x86_64")]
        if is_x86_feature_detected!("ssse3") {
            unsafe {
                return ssse3_u8(input, output, order, white);
            }
        }
        #[cfg(target_arch = "aarch64")]
        unsafe {
            return neon_u8(input, output, order, white);
        }
        #[allow(unreachable_code)]
        scalar_u8(input, output, order, white)
    }
    #[test]
    fn apply_refuses_an_output_of_another_size() {
        let color = Color::new("GRB", Some("accurate")).unwrap();
        for (input, output) in [(30, 39), (30, 41), (30, 0), (31, 40), (0, 4)] {
            let apply = || color.apply(&vec![1; input], &mut vec![0; output]);
            assert!(std::panic::catch_unwind(apply).is_err());
        }
        color.apply(&[1; 30], &mut [0; 40]);
    }
    /// The kernels for ARM rely on it, so each computer has to find it out.
    #[test]
    fn every_way_to_a_kernel_refuses_what_it_could_not_take() {
        fn refuses<L: Copy + Default>(transform: fn(&[L], &mut [L], [usize; 3], White)) {
            let refused = |input, output, white| {
                let (input, mut output) = (vec![L::default(); input], vec![L::default(); output]);
                let call = std::panic::AssertUnwindSafe(|| {
                    transform(&input, &mut output, [1, 0, 2], white);
                });
                std::panic::catch_unwind(call).is_err()
            };
            for white in [White::None, White::Zero, White::Brighter, White::Accurate] {
                let sent = if white == White::None { 300 } else { 400 };
                assert!(!refused(300, sent, white), "{white:?}");
                for (input, output) in [(300, sent - 1), (300, sent + 1), (300, 0), (301, sent)] {
                    assert!(refused(input, output, white), "{white:?} {input} {output}");
                }
            }
            // Four levels for each LED, which the kernels would take for three.
            assert!(refused(400, 400, White::Given));
            assert!(refused(300, 400, White::Given));
        }
        refuses(super::u8);
        refuses(super::f32);
        refuses(super::f64);
    }
    #[test]
    fn all_orders_modes_offsets_and_tails() {
        for order in [
            [0, 1, 2],
            [0, 2, 1],
            [1, 0, 2],
            [1, 2, 0],
            [2, 0, 1],
            [2, 1, 0],
        ] {
            for white in [White::None, White::Zero, White::Brighter, White::Accurate] {
                for pixels in [0, 1, 2, 3, 4, 5, 7, 8, 9, 31, 170, 171] {
                    for offset in 0..4 {
                        let input: Vec<f64> = (0..pixels * 3 + offset)
                            .map(|i| ((i * 71 % 523) as f64 - 100.0) * 0.875)
                            .collect();
                        let input = &input[offset..];
                        let width = if white == White::None { 3 } else { 4 };
                        let mut a = vec![f64::NAN; pixels * width + offset];
                        let mut b = a.clone();
                        scalar_f64(input, &mut a[offset..], order, white);
                        candidate_f64(input, &mut b[offset..], order, white);
                        assert_eq!(&a[offset..], &b[offset..]);
                        assert!(b[..offset].iter().all(|x| x.is_nan()));
                        let input: Vec<f32> = input.iter().map(|x| *x as f32).collect();
                        let mut a = vec![f32::NAN; pixels * width + offset];
                        let mut b = a.clone();
                        scalar_f32(&input, &mut a[offset..], order, white);
                        candidate_f32(&input, &mut b[offset..], order, white);
                        assert_eq!(&a[offset..], &b[offset..]);
                        assert!(b[..offset].iter().all(|x| x.is_nan()));
                        let input: Vec<u8> = (0..pixels * 3 + offset)
                            .map(|i| (i * 71 % 256) as u8)
                            .collect();
                        let mut a = vec![199; pixels * width + offset];
                        let mut b = a.clone();
                        scalar_u8(&input[offset..], &mut a[offset..], order, white);
                        candidate_u8(&input[offset..], &mut b[offset..], order, white);
                        assert_eq!(a, b);
                    }
                }
            }
        }
    }
    #[test]
    #[ignore]
    fn benchmark_color_transforms() {
        for pixels in [170, 50_000] {
            for white in [White::None, White::Zero, White::Brighter, White::Accurate] {
                let width = if white == White::None { 3 } else { 4 };
                let input: Vec<f64> = (0..pixels * 3)
                    .map(|i| ((i * 71 % 523) as f64 - 100.0) * 0.875)
                    .collect();
                let small: Vec<f32> = input.iter().map(|x| *x as f32).collect();
                let mut output = vec![0.0; pixels * width];
                let mut out32 = vec![0.0; pixels * width];
                let bytes: Vec<u8> = (0..pixels * 3).map(|i| (i * 71 % 256) as u8).collect();
                let mut out8 = vec![0; pixels * width];
                let n = if pixels == 170 { 10000 } else { 100 };
                for trial in 0..7 {
                    // Reverse matched order across repeats; keep every raw result.
                    for candidate in if trial % 2 == 0 {
                        [false, true]
                    } else {
                        [true, false]
                    } {
                        let f = if candidate { candidate_u8 } else { scalar_u8 };
                        let start = Instant::now();
                        for _ in 0..n {
                            f(black_box(&bytes), black_box(&mut out8), [2, 0, 1], white);
                        }
                        println!(
                            "color-transform pixels={pixels} kind=u8 white={} trial={trial} candidate={candidate} ns={}",
                            white as u8,
                            start.elapsed().as_nanos() / n
                        );
                        let f = if candidate { candidate_f64 } else { scalar_f64 };
                        let start = Instant::now();
                        for _ in 0..n {
                            f(black_box(&input), black_box(&mut output), [2, 0, 1], white);
                        }
                        println!(
                            "color-transform pixels={pixels} kind=f64 white={} trial={trial} candidate={candidate} ns={}",
                            white as u8,
                            start.elapsed().as_nanos() / n
                        );
                        let f = if candidate { candidate_f32 } else { scalar_f32 };
                        let start = Instant::now();
                        for _ in 0..n {
                            f(black_box(&small), black_box(&mut out32), [2, 0, 1], white);
                        }
                        println!(
                            "color-transform pixels={pixels} kind=f32 white={} trial={trial} candidate={candidate} ns={}",
                            white as u8,
                            start.elapsed().as_nanos() / n
                        );
                    }
                }
            }
        }
    }
}
