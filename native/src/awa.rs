//! AWA, the serial protocol of HyperSerial: Adalight's frame with check bytes after it.
use crate::{
    color::{Color, White},
    encoders::{encode, pack_serial},
};
use pyo3::{exceptions::PyValueError, prelude::*, types::PyBytes};

/// The receivers refuse a frame of more.
const MOST_LEDS: usize = 4096;

#[pyfunction]
pub fn encode_awa(
    py: Python<'_>,
    frame: &Bound<'_, PyAny>,
    kind: u8,
    count: usize,
    order: &str,
    white: Option<&str>,
    calibration: Option<[u8; 4]>,
) -> PyResult<Py<PyBytes>> {
    if !(1..=MOST_LEDS).contains(&count) {
        return Err(PyValueError::new_err("invalid AWA count"));
    }
    let color = Color::new(order, white.unwrap_or("None")).map_err(PyValueError::new_err)?;
    if calibration.is_some() && color.white != White::None {
        return Err(PyValueError::new_err(
            "a calibration is for the white that the receiver makes",
        ));
    }
    encode(py, frame, kind, count * color.given_channels(), |levels| {
        pack(levels, color, calibration)
    })
}

fn pack(levels: &[u8], color: Color, calibration: Option<[u8; 4]>) -> Vec<u8> {
    let letters = match (color.white, calibration) {
        (White::None, None) => b"Awa",
        (White::None, Some(_)) => b"AwA",
        _ => b"AWa",
    };
    let mut out = pack_serial(letters, levels, color, 4 + 3);
    out.extend(calibration.into_iter().flatten());
    let check = check_bytes(&out[6..]);
    out.extend_from_slice(&check);
    out
}

/// Three sums over the data, each modulo 255: of its bytes, of the first sum after
/// each byte, and of each byte XOR its place.
fn check_bytes(data: &[u8]) -> [u8; 3] {
    let sums = add(data);
    // A receiver that gave up a frame may take the last byte for the A of a header.
    let placed = match (sums.placed % 255) as u8 {
        b'A' => 0xaa,
        other => other,
    };
    [(sums.plain % 255) as u8, (sums.running % 255) as u8, placed]
}

/// The sums before their modulo, which can wait for the end: `running` is the largest,
/// and 256 MiB of 255s still fit.
#[derive(Clone, Copy, Debug, Default, PartialEq)]
struct Sums {
    plain: u64,
    running: u64,
    placed: u64,
}
impl Sums {
    /// Adds the bytes that come after the first `place` ones, one at a time.
    fn add_tail(mut self, place: usize, tail: &[u8]) -> Self {
        for (place, &byte) in (place..).zip(tail) {
            self.plain += u64::from(byte);
            self.running += self.plain;
            self.placed += u64::from(byte ^ place as u8);
        }
        self
    }
}

fn add(data: &[u8]) -> Sums {
    #[cfg(target_arch = "x86_64")]
    if std::arch::is_x86_feature_detected!("avx2") {
        // SAFETY: the CPU has AVX2.
        return unsafe { add_avx2(data) };
    }
    add_bytewise(data)
}

fn add_bytewise(data: &[u8]) -> Sums {
    Sums::default().add_tail(0, data)
}

// In a block, a byte counts in `running` once for itself and once for each byte after it,
// and the plain sum from before the block once for each byte of the block.
#[cfg(target_arch = "x86_64")]
#[target_feature(enable = "avx2")]
unsafe fn add_avx2(data: &[u8]) -> Sums {
    use std::arch::x86_64::*;
    const BLOCK: usize = 32;
    let (blocks, tail) = data.as_chunks::<BLOCK>();
    let zero = _mm256_setzero_si256();
    let ones = _mm256_set1_epi16(1);
    let low_halves = _mm256_set1_epi64x(0xffff_ffff);
    let first = _mm256_setr_epi8(
        0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16, 17, 18, 19, 20, 21, 22, 23, 24,
        25, 26, 27, 28, 29, 30, 31,
    );
    let weights = _mm256_sub_epi8(_mm256_set1_epi8(BLOCK as i8), first);
    let mut place = first;
    // Four u64 each. `before` adds up the plain sum from before every block.
    let (mut plain, mut before, mut weighted, mut placed) = (zero, zero, zero, zero);
    for block in blocks {
        // SAFETY: a block has 32 bytes, and the load needs no alignment.
        let bytes = unsafe { _mm256_loadu_si256(block.as_ptr().cast()) };
        before = _mm256_add_epi64(before, plain);
        plain = _mm256_add_epi64(plain, _mm256_sad_epu8(bytes, zero));
        placed = _mm256_add_epi64(
            placed,
            _mm256_sad_epu8(_mm256_xor_si256(bytes, place), zero),
        );
        place = _mm256_add_epi8(place, _mm256_set1_epi8(BLOCK as i8));
        // Two products are at most 255 * (32 + 31), so the i16 don't saturate.
        let pairs = _mm256_maddubs_epi16(bytes, weights);
        let fours = _mm256_madd_epi16(pairs, ones);
        weighted = _mm256_add_epi64(weighted, _mm256_and_si256(fours, low_halves));
        weighted = _mm256_add_epi64(weighted, _mm256_srli_epi64::<32>(fours));
    }
    let sum = |lanes: __m256i| {
        let mut out = [0u64; 4];
        // SAFETY: the array has 32 bytes, and the store needs no alignment.
        unsafe { _mm256_storeu_si256(out.as_mut_ptr().cast(), lanes) };
        out.iter().sum::<u64>()
    };
    Sums {
        plain: sum(plain),
        running: BLOCK as u64 * sum(before) + sum(weighted),
        placed: sum(placed),
    }
    .add_tail(data.len() - tail.len(), tail)
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::{hint::black_box, time::Instant};

    /// frameState.addFletcher of the receivers.
    fn receiver(data: &[u8]) -> Sums {
        let (mut plain, mut running, mut placed) = (0, 0, 0);
        for (place, &byte) in data.iter().enumerate() {
            plain = (plain + u64::from(byte)) % 255;
            running = (running + plain) % 255;
            placed = (placed + u64::from(byte ^ place as u8)) % 255;
        }
        Sums {
            plain,
            running,
            placed,
        }
    }

    type Kernel = (&'static str, fn(&[u8]) -> Sums);

    fn kernels() -> Vec<Kernel> {
        #[allow(unused_mut)]
        let mut kernels: Vec<Kernel> = vec![("bytewise", add_bytewise)];
        #[cfg(target_arch = "x86_64")]
        if std::arch::is_x86_feature_detected!("avx2") {
            // SAFETY: the CPU has AVX2.
            kernels.push(("avx2", |data| unsafe { add_avx2(data) }));
        }
        kernels
    }

    fn assert_as_the_receiver(data: &[u8]) {
        let expected = receiver(data);
        for (name, kernel) in kernels() {
            let sums = kernel(data);
            let rest = Sums {
                plain: sums.plain % 255,
                running: sums.running % 255,
                placed: sums.placed % 255,
            };
            assert_eq!(rest, expected, "{name}, {} bytes", data.len());
        }
    }

    #[test]
    fn every_kernel_adds_as_the_receiver_does() {
        let mut seed = 0x1234_5678_9abc_def0_u64;
        let mut random = || {
            seed = seed
                .wrapping_mul(6364136223846793005)
                .wrapping_add(1442695040888963407);
            (seed >> 33) as usize
        };
        let noise: Vec<u8> = (0..20_000).map(|_| random() as u8).collect();
        let lengths = (0..=100).chain([127, 128, 129, 255, 256, 257, 287, 288, 289]);
        for length in lengths.chain((0..50).map(|_| random() % 16_384)) {
            for offset in 0..32 {
                assert_as_the_receiver(&noise[offset..offset + length]);
            }
        }
    }

    #[test]
    fn no_sum_overflows() {
        for length in [MOST_LEDS * 4, MOST_LEDS * 3 + 4, 1 << 24] {
            assert_as_the_receiver(&vec![255; length]);
        }
        // And as far as the comment of Sums promises.
        let bytes = 256_u128 << 20;
        assert!(bytes * (bytes + 1) / 2 * 255 < u128::from(u64::MAX));
    }

    #[test]
    fn the_third_check_byte_is_never_an_a() {
        assert_eq!(check_bytes(&[0x41]), [0x41, 0x41, 0xaa]);
        assert_eq!(check_bytes(&[0x40, 0]), [0x40, 0x80, 0xaa]);
        assert_eq!(check_bytes(&[0xff]), [0, 0, 0]);
    }

    #[test]
    #[ignore = "manual benchmark of the checksum; no CI timing threshold"]
    fn benchmark_checksum() {
        let mut kernels = kernels();
        kernels.insert(0, ("receiver", receiver));
        for length in [30, 90, 300, 900, 1800, 9000, 16_384] {
            let data: Vec<u8> = (0..length).map(|i| (i * 79) as u8).collect();
            let loops = 2_000_000 / (length as u32 + 100);
            let mut times = vec![Vec::new(); kernels.len()];
            for _ in 0..31 {
                for ((_, kernel), times) in kernels.iter().zip(&mut times) {
                    let start = Instant::now();
                    for _ in 0..loops {
                        black_box(kernel(black_box(&data)));
                    }
                    times.push(start.elapsed().as_nanos() as f64 / f64::from(loops));
                }
            }
            for ((name, _), times) in kernels.iter().zip(&mut times) {
                times.sort_by(f64::total_cmp);
                println!(
                    "awa-checksum bytes={length} kernel={name} median_ns={:.1}",
                    times[15]
                );
            }
        }
    }
}
