//! AWA, the serial protocol of HyperSerial: Adalight's frame with check bytes after it.
use crate::{
    buffer::NumericPolicy,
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
    white: &str,
    calibration: Option<[u8; 4]>,
) -> PyResult<Py<PyBytes>> {
    if !(1..=MOST_LEDS).contains(&count) {
        return Err(PyValueError::new_err("invalid AWA count"));
    }
    let color = Color::new(order, white).map_err(PyValueError::new_err)?;
    if calibration.is_some() && color.white != White::None {
        return Err(PyValueError::new_err(
            "a calibration is for the white that the receiver makes",
        ));
    }
    encode(py, frame, kind, count, NumericPolicy::Wrap, |rgb| {
        pack(rgb, color, calibration)
    })
}

fn pack(rgb: &[u8], color: Color, calibration: Option<[u8; 4]>) -> Vec<u8> {
    let letters = match (color.white, calibration) {
        (White::None, None) => b"Awa",
        (White::None, Some(_)) => b"AwA",
        _ => b"AWa",
    };
    let mut out = pack_serial(letters, rgb, color, 4 + 3);
    out.extend(calibration.into_iter().flatten());
    let check = check_bytes(&out[6..]);
    out.extend_from_slice(&check);
    out
}

/// Three sums over the data, each modulo 255: of its bytes, of the first sum after
/// each byte, and of each byte XOR its place.
fn check_bytes(data: &[u8]) -> [u8; 3] {
    let sums = add_bytewise(data);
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

fn add_bytewise(data: &[u8]) -> Sums {
    Sums::default().add_tail(0, data)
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
        vec![("bytewise", add_bytewise)]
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
