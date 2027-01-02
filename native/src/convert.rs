//! Levels as bytes: cut off, and clamped to 0 to 255, in every protocol.
//!
//! A kernel says whether some level is NaN, which no byte stands for. It writes 0 there, and
//! the caller sends nothing of that frame.

/// A format of levels that has kernels.
pub trait Level: Copy {
    /// True if a level is NaN. Panics unless there is a byte for each level.
    fn clamp_all(levels: &[Self], bytes: &mut [u8]) -> bool;
}
impl Level for f32 {
    fn clamp_all(levels: &[Self], bytes: &mut [u8]) -> bool {
        assert_eq!(levels.len(), bytes.len());
        #[cfg(target_arch = "x86_64")]
        if x86::avx512_available() {
            // SAFETY: all required CPU/OS features checked; lengths match.
            return unsafe { x86::f32_avx512(levels, bytes) };
        }
        #[cfg(target_arch = "x86_64")]
        if std::arch::is_x86_feature_detected!("avx2") {
            // SAFETY: feature detection dominates this call; slice lengths match.
            return unsafe { x86::f32_avx2(levels, bytes) };
        }
        #[cfg(target_arch = "x86_64")]
        if std::arch::is_x86_feature_detected!("sse2") {
            // SAFETY: checked feature and equal slice lengths.
            return unsafe { x86::f32_sse2(levels, bytes) };
        }
        // On ARM the compiler's vector loop was faster than NEON by hand.
        scalar_f32(levels, bytes)
    }
}
impl Level for f64 {
    fn clamp_all(levels: &[Self], bytes: &mut [u8]) -> bool {
        assert_eq!(levels.len(), bytes.len());
        #[cfg(target_arch = "x86_64")]
        if x86::avx512_available() {
            // SAFETY: all required CPU/OS features checked; lengths match.
            return unsafe { x86::f64_avx512(levels, bytes) };
        }
        #[cfg(target_arch = "x86_64")]
        if std::arch::is_x86_feature_detected!("avx2") {
            // SAFETY: feature detection dominates this call; slice lengths match.
            return unsafe { x86::f64_avx2(levels, bytes) };
        }
        #[cfg(target_arch = "x86_64")]
        if std::arch::is_x86_feature_detected!("sse2") {
            // SAFETY: checked feature and equal slice lengths.
            return unsafe { x86::f64_sse2(levels, bytes) };
        }
        scalar_f64(levels, bytes)
    }
}

/// Convert a whole frame, or refuse it. The bytes may change then, so nothing may read
/// them.
pub fn to_bytes<L: Level>(levels: &[L], bytes: &mut [u8]) -> Result<(), &'static str> {
    if L::clamp_all(levels, bytes) {
        return Err("a level is NaN");
    }
    Ok(())
}

macro_rules! scalar {
    ($name:ident, $level:ty) => {
        pub(crate) fn $name(input: &[$level], output: &mut [u8]) -> bool {
            let mut nan = false;
            for (&value, target) in input.iter().zip(output) {
                nan |= value.is_nan();
                // Rust's cast cuts off and clamps.
                *target = value as u8;
            }
            nan
        }
    };
}
scalar!(scalar_f32, f32);
scalar!(scalar_f64, f64);

/// The lowest 32 bit integer stands for NaN and all that is below it, and the packs at the
/// end make 0 of it, as of anything negative. `max` and `min` give their second operand if one
/// is NaN.
#[cfg(target_arch = "x86_64")]
pub(crate) mod x86 {
    use std::arch::x86_64::*;

    #[inline]
    pub(crate) fn avx512_available() -> bool {
        // Standard runtime detection includes the OS extended-state support.
        std::arch::is_x86_feature_detected!("avx512f")
            && std::arch::is_x86_feature_detected!("avx512dq")
            && std::arch::is_x86_feature_detected!("avx512bw")
            && std::arch::is_x86_feature_detected!("avx512vl")
    }
    #[target_feature(enable = "avx512f,avx512dq,avx512bw,avx512vl")]
    pub(crate) unsafe fn f64_avx512(input: &[f64], output: &mut [u8]) -> bool {
        let (inputs, inputs_tail) = input.as_chunks::<8>();
        let (outputs, outputs_tail) = output.as_chunks_mut::<8>();
        let mut nan = 0;
        for (input, output) in inputs.iter().zip(outputs.iter_mut()) {
            // SAFETY: exact eight-value chunk; loadu permits unaligned reads.
            let v = unsafe { _mm512_loadu_pd(input.as_ptr()) };
            nan |= _mm512_cmp_pd_mask::<_CMP_UNORD_Q>(v, v);
            // What is too large for an integer becomes the largest one, and that 255.
            let integers = _mm512_cvttpd_epu32(_mm512_max_pd(v, _mm512_setzero_pd()));
            let bytes = _mm256_cvtusepi32_epi8(integers);
            output.copy_from_slice(&_mm_cvtsi128_si64(bytes).to_ne_bytes());
        }
        super::scalar_f64(inputs_tail, outputs_tail) | (nan != 0)
    }
    #[target_feature(enable = "avx512f,avx512dq,avx512bw,avx512vl")]
    pub(crate) unsafe fn f32_avx512(input: &[f32], output: &mut [u8]) -> bool {
        let (inputs, inputs_tail) = input.as_chunks::<16>();
        let (outputs, outputs_tail) = output.as_chunks_mut::<16>();
        let mut nan = 0;
        for (input, output) in inputs.iter().zip(outputs.iter_mut()) {
            // SAFETY: exact sixteen-value chunk; unaligned reads supported.
            let v = unsafe { _mm512_loadu_ps(input.as_ptr()) };
            nan |= _mm512_cmp_ps_mask::<_CMP_UNORD_Q>(v, v);
            // What is too large for an integer becomes the largest one, and that 255.
            let integers = _mm512_cvttps_epu32(_mm512_max_ps(v, _mm512_setzero_ps()));
            let bytes = _mm512_cvtusepi32_epi8(integers);
            // SAFETY: output chunk owns exactly sixteen writable bytes; storeu
            // requires no alignment and retains no pointer beyond this call.
            unsafe { _mm_storeu_si128(output.as_mut_ptr().cast(), bytes) };
        }
        super::scalar_f32(inputs_tail, outputs_tail) | (nan != 0)
    }

    #[target_feature(enable = "sse2")]
    pub(crate) unsafe fn f64_sse2(input: &[f64], output: &mut [u8]) -> bool {
        let (inputs, inputs_tail) = input.as_chunks::<2>();
        let (outputs, outputs_tail) = output.as_chunks_mut::<2>();
        let most = _mm_set1_pd(255.0);
        let mut nan = 0;
        for (input, output) in inputs.iter().zip(outputs.iter_mut()) {
            // SAFETY: exact two-value chunk; loadu accepts unaligned addresses.
            let v = unsafe { _mm_loadu_pd(input.as_ptr()) };
            nan |= _mm_movemask_pd(_mm_cmpunord_pd(v, v));
            let integers = _mm_cvttpd_epi32(_mm_min_pd(most, v));
            let words = _mm_packs_epi32(integers, integers);
            let bytes = _mm_cvtsi128_si32(_mm_packus_epi16(words, words));
            output.copy_from_slice(&(bytes as u16).to_ne_bytes());
        }
        super::scalar_f64(inputs_tail, outputs_tail) | (nan != 0)
    }
    #[target_feature(enable = "sse2")]
    pub(crate) unsafe fn f32_sse2(input: &[f32], output: &mut [u8]) -> bool {
        let (inputs, inputs_tail) = input.as_chunks::<4>();
        let (outputs, outputs_tail) = output.as_chunks_mut::<4>();
        let most = _mm_set1_ps(255.0);
        let mut nan = 0;
        for (input, output) in inputs.iter().zip(outputs.iter_mut()) {
            // SAFETY: exact four-value chunk; unaligned reads are supported.
            let v = unsafe { _mm_loadu_ps(input.as_ptr()) };
            nan |= _mm_movemask_ps(_mm_cmpunord_ps(v, v));
            let integers = _mm_cvttps_epi32(_mm_min_ps(most, v));
            let words = _mm_packs_epi32(integers, integers);
            let bytes = _mm_packus_epi16(words, words);
            output.copy_from_slice(&_mm_cvtsi128_si32(bytes).to_ne_bytes());
        }
        super::scalar_f32(inputs_tail, outputs_tail) | (nan != 0)
    }

    #[target_feature(enable = "avx2")]
    pub(crate) unsafe fn f64_avx2(input: &[f64], output: &mut [u8]) -> bool {
        let (inputs, inputs_tail) = input.as_chunks::<4>();
        let (outputs, outputs_tail) = output.as_chunks_mut::<4>();
        let most = _mm256_set1_pd(255.0);
        let mut nan = 0;
        for (input, output) in inputs.iter().zip(outputs.iter_mut()) {
            // SAFETY: each exact chunk holds four readable f64 values; loadu
            // requires no alignment. No pointer is retained or written through.
            let v = unsafe { _mm256_loadu_pd(input.as_ptr()) };
            nan |= _mm256_movemask_pd(_mm256_cmp_pd::<_CMP_UNORD_Q>(v, v));
            let integers = _mm256_cvttpd_epi32(_mm256_min_pd(most, v));
            let words = _mm_packs_epi32(integers, integers);
            let bytes = _mm_packus_epi16(words, words);
            output.copy_from_slice(&_mm_cvtsi128_si32(bytes).to_ne_bytes());
        }
        super::scalar_f64(inputs_tail, outputs_tail) | (nan != 0)
    }

    #[target_feature(enable = "avx2")]
    pub(crate) unsafe fn f32_avx2(input: &[f32], output: &mut [u8]) -> bool {
        let (inputs, inputs_tail) = input.as_chunks::<8>();
        let (outputs, outputs_tail) = output.as_chunks_mut::<8>();
        let most = _mm256_set1_ps(255.0);
        let mut nan = 0;
        for (input, output) in inputs.iter().zip(outputs.iter_mut()) {
            // SAFETY: eight readable f32 values, with unaligned loads allowed.
            let v = unsafe { _mm256_loadu_ps(input.as_ptr()) };
            nan |= _mm256_movemask_ps(_mm256_cmp_ps::<_CMP_UNORD_Q>(v, v));
            let integers = _mm256_cvttps_epi32(_mm256_min_ps(most, v));
            let words = _mm_packs_epi32(
                _mm256_castsi256_si128(integers),
                _mm256_extracti128_si256::<1>(integers),
            );
            let bytes = _mm_packus_epi16(words, words);
            output.copy_from_slice(&_mm_cvtsi128_si64(bytes).to_ne_bytes());
        }
        super::scalar_f32(inputs_tail, outputs_tail) | (nan != 0)
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    type Kernel<L> = fn(&[L], &mut [u8]) -> bool;
    /// What this computer can run.
    fn kernels() -> Vec<(&'static str, Kernel<f64>, Kernel<f32>)> {
        #[cfg_attr(not(target_arch = "x86_64"), expect(unused_mut))]
        let mut kernels: Vec<(&str, Kernel<f64>, Kernel<f32>)> = vec![
            ("scalar", scalar_f64, scalar_f32),
            ("dispatch", f64::clamp_all, f32::clamp_all),
        ];
        #[cfg(target_arch = "x86_64")]
        {
            if std::arch::is_x86_feature_detected!("sse2") {
                // SAFETY: guarded ISA; the callers below pass matching lengths.
                kernels.push((
                    "sse2",
                    |i, o| unsafe { x86::f64_sse2(i, o) },
                    |i, o| unsafe { x86::f32_sse2(i, o) },
                ));
            }
            if std::arch::is_x86_feature_detected!("avx2") {
                // SAFETY: guarded ISA; the callers below pass matching lengths.
                kernels.push((
                    "avx2",
                    |i, o| unsafe { x86::f64_avx2(i, o) },
                    |i, o| unsafe { x86::f32_avx2(i, o) },
                ));
            }
            if x86::avx512_available() {
                // SAFETY: guarded ISA; the callers below pass matching lengths.
                kernels.push((
                    "avx512",
                    |i, o| unsafe { x86::f64_avx512(i, o) },
                    |i, o| unsafe { x86::f32_avx512(i, o) },
                ));
            }
        }
        kernels
    }
    /// One level, by comparisons alone.
    fn byte(level: f64) -> u8 {
        (1..=255)
            .rev()
            .find(|&n| level >= f64::from(n))
            .unwrap_or(0)
    }
    fn check(input: &[f64]) {
        let input32: Vec<f32> = input.iter().map(|&v| v as f32).collect();
        let nan = input.iter().any(|v| v.is_nan());
        let expected: Vec<u8> = input.iter().map(|&v| byte(v)).collect();
        let expected32: Vec<u8> = input32.iter().map(|&v| byte(v.into())).collect();
        for (name, of_f64, of_f32) in kernels() {
            let mut output = vec![93; input.len()];
            assert_eq!(of_f64(input, &mut output), nan, "{name}");
            assert_eq!(output, expected, "{name}");
            output.fill(93);
            assert_eq!(of_f32(&input32, &mut output), nan, "{name}");
            assert_eq!(output, expected32, "{name}");
        }
    }

    #[test]
    fn every_kernel_clamps_in_every_lane_tail_and_alignment() {
        let edges = [
            f64::NEG_INFINITY,
            -f64::MAX,
            -2147483649.0,
            -1.0,
            -0.999999999,
            -0.0,
            0.99999,
            127.999,
            254.999,
            255.0,
            255.99999,
            256.0,
            2147483648.0,
            1e300,
            f64::INFINITY,
            f64::NAN,
        ];
        for offset in 0..8 {
            for len in 1..=65 {
                let mut values: Vec<f64> = (0..len + offset)
                    .map(|i| ((i * 7919) % 256) as f64 + 0.25)
                    .collect();
                for lane in offset..offset + len {
                    let before = values[lane];
                    for edge in edges {
                        values[lane] = edge;
                        check(&values[offset..]);
                    }
                    values[lane] = before;
                }
            }
        }
    }
    #[test]
    fn every_kernel_clamps_random_levels() {
        let mut seed = 0x123456789abcdef0u64;
        for spread in [1.0, 300.0, 1e6, 1e12, 1e300] {
            let mut input = Vec::new();
            for _ in 0..1025 {
                seed = seed
                    .wrapping_mul(6364136223846793005)
                    .wrapping_add(1442695040888963407);
                input.push(((seed >> 11) as f64 / (1u64 << 52) as f64 - 1.0) * spread);
            }
            check(&input);
        }
    }
    #[test]
    #[ignore = "manual isolated conversion benchmark; no CI timing threshold"]
    fn benchmark_supported_kernels() {
        use std::{
            hint::black_box,
            time::{Duration, Instant},
        };
        let mut kernels = kernels();
        // 170, 10,000 and 50,000 LEDs.
        for channels in [510, 30_000, 150_000] {
            let input: Vec<f64> = (0..channels)
                .map(|i| ((i * 7919) % 256) as f64 + 0.25)
                .collect();
            let input32: Vec<f32> = input.iter().map(|&v| v as f32).collect();
            let mut out = vec![0; input.len()];
            // Rotate order each repeat so dispatch is not always measured last.
            for repeat in 0..3 {
                kernels.rotate_left(1);
                for &(name, of_f64, of_f32) in &kernels {
                    for dtype in ["float64", "float32"] {
                        let start = Instant::now();
                        let mut frames = 0u64;
                        while start.elapsed() < Duration::from_secs(1) {
                            for _ in 0..100 {
                                let nan = if dtype == "float64" {
                                    of_f64(black_box(&input), black_box(&mut out))
                                } else {
                                    of_f32(black_box(&input32), black_box(&mut out))
                                };
                                assert!(!black_box(nan));
                            }
                            frames += 100;
                        }
                        println!(
                            "{{\"scope\":\"conversion and numeric validation only; excludes owning snapshot, packing and Python\",\"backend\":\"{name}\",\"dtype\":\"{dtype}\",\"channels\":{channels},\"repeat\":{repeat},\"frames\":{frames},\"seconds\":{},\"arch\":\"{}\"}}",
                            start.elapsed().as_secs_f64(),
                            std::env::consts::ARCH
                        );
                    }
                }
            }
        }
    }
}
