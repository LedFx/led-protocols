//! Vendor byte encoding only. The caller retains its serial/SDK/DTLS transport.
//! Adalight is by Adafruit's LEDstream sketch, AWA by HyperHDR and HyperSerial, OpenRGB by its
//! SDK document, and Govee's segments by OpenRGB, as Govee describes none. The pages in
//! docs/protocols have the links.
use crate::{
    color::{Color, White},
    convert::to_bytes,
    hue::{self, HueLayout},
    input::Input,
    original::Original,
    pace,
    transport::os_error,
    yeelight,
};
use pyo3::{exceptions::PyValueError, prelude::*, sync::MutexExt, types::PyBytes};
use std::{io, sync::Mutex};

#[derive(Default)]
pub(crate) struct Channels {
    original: Original,
    converted: Vec<u8>,
}
impl Channels {
    pub(crate) fn snapshot(
        &mut self,
        py: Python<'_>,
        input: &Input,
        kind: u8,
        count: usize,
    ) -> PyResult<()> {
        if kind > 2 {
            return Err(PyValueError::new_err("unsupported normalized format"));
        }
        self.original.snapshot(py, input, kind, count)
    }
    #[cfg(test)]
    pub(crate) fn test_bytes(&mut self, bytes: Vec<u8>) {
        self.original.bytes = bytes;
        self.original.kind = 0;
    }
    pub(crate) fn convert(&mut self) -> Result<&[u8], &'static str> {
        let input = &self.original;
        if input.kind == 0 {
            return Ok(&input.bytes);
        }
        let bytes = &mut self.converted;
        if input.kind == 1 {
            bytes.resize(input.floats.len(), 0);
            to_bytes(&input.floats, bytes)?;
        } else {
            bytes.resize(input.doubles.len(), 0);
            to_bytes(&input.doubles, bytes)?;
        }
        Ok(&self.converted)
    }
}

/// Why a frame did not go out: its levels, or the transport.
#[derive(Debug)]
pub(crate) enum SendError {
    Frame(&'static str),
    Transport(io::Error),
}
impl From<SendError> for PyErr {
    fn from(failure: SendError) -> Self {
        match failure {
            SendError::Frame(message) => PyValueError::new_err(message),
            SendError::Transport(failure) => os_error(failure),
        }
    }
}

#[pyclass]
pub struct RGBGather {
    indices: Vec<usize>,
    order: [usize; 3],
    inner: Mutex<Channels>,
}
#[pymethods]
impl RGBGather {
    #[new]
    fn new(indices: Vec<usize>, color_order: &str) -> PyResult<Self> {
        if indices.is_empty() || indices.len() > 1_000_000 {
            return Err(PyValueError::new_err("invalid RGB count"));
        }
        let mut seen = vec![false; indices.len()];
        for &index in &indices {
            if index >= seen.len() || seen[index] {
                return Err(PyValueError::new_err(
                    "indices must form a complete permutation",
                ));
            }
            seen[index] = true;
        }
        let color = Color::new(color_order, None).map_err(PyValueError::new_err)?;
        Ok(Self {
            indices,
            order: color.order,
            inner: Mutex::new(Channels::default()),
        })
    }
    fn encode(&self, py: Python<'_>, frame: &Bound<'_, PyAny>, kind: u8) -> PyResult<Py<PyBytes>> {
        let input = Input::new(frame)?;
        let result = {
            let mut state = self
                .inner
                .lock_py_attached(py)
                .map_err(|_| PyValueError::new_err("encoder lock poisoned"))?;
            state.snapshot(py, &input, kind, self.indices.len() * 3)?;
            let state = &mut *state;
            pace::encoding(py, self.indices.len() * 3, || {
                let rgb = state.convert()?;
                let leds = rgb.as_chunks::<3>().0;
                let ordered: Vec<[u8; 3]> = if self.order == Color::RGB.order {
                    self.indices.iter().map(|&index| leds[index]).collect()
                } else {
                    let order = |led: [u8; 3]| self.order.map(|channel| led[channel]);
                    self.indices
                        .iter()
                        .map(|&index| order(leds[index]))
                        .collect()
                };
                Ok::<_, &'static str>(ordered.into_flattened())
            })
        };
        input.release(py);
        Ok(PyBytes::new(py, &result.map_err(PyValueError::new_err)?).unbind())
    }
}

pub(crate) fn encode<F>(
    py: Python<'_>,
    frame: &Bound<'_, PyAny>,
    kind: u8,
    values: usize,
    pack: F,
) -> PyResult<Py<PyBytes>>
where
    F: FnOnce(&[u8]) -> Vec<u8> + Send,
{
    let packet = convert(py, frame, kind, values, pack)?;
    Ok(PyBytes::new(py, &packet).unbind())
}

/// Snapshot and convert the frame, then pack its RGB bytes.
fn convert<F, T>(
    py: Python<'_>,
    frame: &Bound<'_, PyAny>,
    kind: u8,
    values: usize,
    pack: F,
) -> PyResult<T>
where
    F: FnOnce(&[u8]) -> T + Send,
    T: Send,
{
    let input = Input::new(frame)?;
    let mut channels = Channels::default();
    channels.snapshot(py, &input, kind, values)?;
    let result = pace::encoding(py, values, || channels.convert().map(pack));
    input.release(py);
    result.map_err(PyValueError::new_err)
}

#[pyfunction]
pub fn encode_adalight(
    py: Python<'_>,
    frame: &Bound<'_, PyAny>,
    kind: u8,
    count: usize,
    order: &str,
) -> PyResult<Py<PyBytes>> {
    if !(1..=65536).contains(&count) {
        return Err(PyValueError::new_err("invalid Adalight count"));
    }
    let color = Color::new(order, None).map_err(PyValueError::new_err)?;
    encode(py, frame, kind, count * 3, |rgb| {
        pack_serial(b"Ada", rgb, color, 0)
    })
}

#[pyfunction]
pub fn encode_openrgb(
    py: Python<'_>,
    frame: &Bound<'_, PyAny>,
    kind: u8,
    count: usize,
    device_id: u32,
) -> PyResult<Py<PyBytes>> {
    if !(1..=65535).contains(&count) {
        return Err(PyValueError::new_err("invalid OpenRGB count"));
    }
    encode(py, frame, kind, count * 3, |rgb| {
        pack_openrgb(rgb, count, device_id)
    })
}

#[pyfunction]
#[allow(clippy::too_many_arguments)]
pub fn encode_hue(
    py: Python<'_>,
    frame: &Bound<'_, PyAny>,
    kind: u8,
    count: usize,
    identifier: Vec<u8>,
    ids: Vec<u8>,
    sequence: u8,
) -> PyResult<Py<PyBytes>> {
    let layout = HueLayout::new(&identifier, &ids, sequence).map_err(hue::error)?;
    if ids.len() != count {
        return Err(PyValueError::new_err("invalid Hue metadata"));
    }
    encode(py, frame, kind, count * 3, |rgb| layout.into_packet(rgb))
}

#[pyfunction]
pub fn encode_govee(
    py: Python<'_>,
    frame: &Bound<'_, PyAny>,
    kind: u8,
    count: usize,
    stretch: bool,
) -> PyResult<Py<PyBytes>> {
    if !(1..=255).contains(&count) {
        return Err(PyValueError::new_err("invalid Govee count"));
    }
    encode(py, frame, kind, count * 3, |rgb| {
        pack_govee(rgb, count, stretch)
    })
}

#[pyfunction]
pub fn encode_nanoleaf_anim_data(
    py: Python<'_>,
    frame: &Bound<'_, PyAny>,
    kind: u8,
    count: usize,
    version: u8,
    ids: Vec<u16>,
) -> PyResult<String> {
    crate::nanoleaf::check_layout(version, &ids).map_err(PyValueError::new_err)?;
    if ids.len() != count {
        return Err(PyValueError::new_err("invalid Nanoleaf panel layout"));
    }
    convert(py, frame, kind, count * 3, |rgb| {
        pack_nanoleaf_anim_data(rgb, &ids)
    })
}

#[pyfunction]
pub fn encode_yeelight(
    py: Python<'_>,
    frame: &Bound<'_, PyAny>,
    kind: u8,
    method: &str,
    message_id: u32,
    off_for_black: bool,
) -> PyResult<Py<PyBytes>> {
    let method = yeelight::Method::new(method).map_err(PyValueError::new_err)?;
    encode(py, frame, kind, 3, |rgb| {
        yeelight::music_lines(method, [rgb[0], rgb[1], rgb[2]], message_id, off_for_black)
    })
}

// Portable compiler loops: conservative provisional cutoffs under paired review.
const MEASURED_PACKING: bool = cfg!(any(
    all(
        target_arch = "x86_64",
        any(
            target_os = "linux",
            target_os = "windows",
            target_os = "macos"
        )
    ),
    all(
        target_arch = "aarch64",
        any(target_os = "linux", target_os = "macos")
    )
));
fn pack_openrgb(rgb: &[u8], count: usize, device_id: u32) -> Vec<u8> {
    if MEASURED_PACKING && !cfg!(all(target_arch = "x86_64", target_os = "macos")) && count >= 128 {
        pack_openrgb_bulk(rgb, count, device_id)
    } else {
        pack_openrgb_reference(rgb, count, device_id)
    }
}

/// A frame of the Adalight family: three letters, the LED count less one with its
/// check, and every LED's channels. There is room for `more` bytes after them.
pub(crate) fn pack_serial(letters: &[u8; 3], levels: &[u8], color: Color, more: usize) -> Vec<u8> {
    let count = levels.len() / color.given_channels();
    let [high, low] = ((count - 1) as u16).to_be_bytes();
    let size = 6 + count * color.channels();
    let mut out = Vec::with_capacity(size + more);
    out.extend_from_slice(letters);
    out.extend_from_slice(&[high, low, high ^ low ^ 0x55]);
    if color.keeps_frame() {
        out.extend_from_slice(levels); // no need to fill it with zeros first
    } else {
        out.resize(size, 0);
        color.apply(levels, &mut out[6..]);
    }
    out
}

fn pack_openrgb_reference(rgb: &[u8], count: usize, device_id: u32) -> Vec<u8> {
    let mut out = Vec::with_capacity(22 + count * 4);
    out.extend_from_slice(b"ORGB");
    out.extend_from_slice(&device_id.to_le_bytes());
    out.extend_from_slice(&1050u32.to_le_bytes());
    let size = (6 + count * 4) as u32;
    out.extend_from_slice(&size.to_le_bytes());
    out.extend_from_slice(&size.to_le_bytes());
    out.extend_from_slice(&(count as u16).to_le_bytes());
    for pixel in rgb.as_chunks::<3>().0 {
        out.extend_from_slice(&[pixel[0], pixel[1], pixel[2], 0]);
    }
    out
}

fn pack_govee(rgb: &[u8], count: usize, stretch: bool) -> Vec<u8> {
    // What follows the command 0xb0, without the checksum: stretch, count, colours.
    let [length_high, length_low] = ((2 + rgb.len()) as u16).to_be_bytes();
    let mut raw = Vec::with_capacity(7 + rgb.len());
    raw.extend_from_slice(&[0xbb, length_high, length_low, 0xb0]);
    raw.extend_from_slice(&[u8::from(stretch), count as u8]);
    raw.extend_from_slice(rgb);
    raw.push(raw.iter().fold(0, |sum, b| sum ^ b));
    let mut out = Vec::with_capacity(64 + raw.len().div_ceil(3) * 4);
    out.extend_from_slice(b"{\"msg\": {\"cmd\": \"razer\", \"data\": {\"pt\": \"");
    push_base64(&mut out, &raw);
    out.extend_from_slice(b"\"}}}");
    out
}

/// Append the bytes as Base64 text, filled up with `=`.
pub(crate) fn push_base64(out: &mut Vec<u8>, bytes: &[u8]) {
    const B64: &[u8; 64] = b"ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/";
    for chunk in bytes.chunks(3) {
        let a = chunk[0];
        let b = chunk.get(1).copied().unwrap_or(0);
        let c = chunk.get(2).copied().unwrap_or(0);
        out.extend_from_slice(&[
            B64[(a >> 2) as usize],
            B64[(((a & 3) << 4) | (b >> 4)) as usize],
            if chunk.len() > 1 {
                B64[(((b & 15) << 2) | (c >> 6)) as usize]
            } else {
                b'='
            },
            if chunk.len() > 2 {
                B64[(c & 63) as usize]
            } else {
                b'='
            },
        ]);
    }
}

/// Text animData: panel count, then per panel its ID, one frame, RGB, white 0
/// and transition 0, all separated by single spaces.
fn pack_nanoleaf_anim_data(rgb: &[u8], ids: &[u16]) -> String {
    use std::fmt::Write as _;
    let mut out = String::with_capacity(5 + ids.len() * 28);
    out.push_str(&ids.len().to_string());
    for (id, [r, g, b]) in ids.iter().zip(rgb.as_chunks::<3>().0) {
        write!(out, " {id} 1 {r} {g} {b} 0 0").expect("writing to a String cannot fail");
    }
    out
}

fn pack_openrgb_bulk(rgb: &[u8], count: usize, device_id: u32) -> Vec<u8> {
    let mut output = vec![0; 22 + count * 4];
    output[..4].copy_from_slice(b"ORGB");
    output[4..8].copy_from_slice(&device_id.to_le_bytes());
    output[8..12].copy_from_slice(&1050u32.to_le_bytes());
    output[12..16].copy_from_slice(&((count * 4 + 6) as u32).to_le_bytes());
    output[16..20].copy_from_slice(&((count * 4 + 6) as u32).to_le_bytes());
    output[20..22].copy_from_slice(&(count as u16).to_le_bytes());
    let color = Color {
        white: White::Zero,
        ..Color::RGB
    };
    color.apply(rgb, &mut output[22..]);
    output
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::{hint::black_box, time::Instant};

    #[test]
    #[ignore = "bounded paired compiler packing candidate"]
    fn benchmark_bulk_packing() {
        for pixels in [1, 30, 127, 128, 129, 170, 1024, 50000] {
            let input: Vec<u8> = (0..pixels * 3).map(|i| i as u8).collect();
            let loops = if pixels < 1024 { 10000 } else { 1000 };
            for trial in 0..7 {
                for candidate in if trial % 2 == 0 {
                    [false, true]
                } else {
                    [true, false]
                } {
                    let begin = Instant::now();
                    for _ in 0..loops {
                        let output = if candidate {
                            pack_openrgb_bulk(black_box(&input), pixels, 0)
                        } else {
                            pack_openrgb_reference(black_box(&input), pixels, 0)
                        };
                        black_box(output);
                    }
                    println!(
                        "bulk-pack pixels={pixels} protocol=openrgb trial={trial} candidate={candidate} ns={}",
                        begin.elapsed().as_nanos() / loops
                    );
                }
            }
        }
    }

    #[test]
    fn base64_is_that_of_rfc_4648() {
        for (bytes, text) in [
            ("", ""),
            ("f", "Zg=="),
            ("fo", "Zm8="),
            ("foo", "Zm9v"),
            ("foob", "Zm9vYg=="),
            ("fooba", "Zm9vYmE="),
            ("foobar", "Zm9vYmFy"),
        ] {
            let mut out = Vec::new();
            push_base64(&mut out, bytes.as_bytes());
            assert_eq!(out, text.as_bytes());
        }
    }

    #[test]
    fn nanoleaf_anim_data_lists_each_panel_in_layout_order() {
        assert_eq!(
            pack_nanoleaf_anim_data(&[17, 34, 51, 0, 255, 9], &[65535, 7]),
            "2 65535 1 17 34 51 0 0 7 1 0 255 9 0 0"
        );
    }

    #[test]
    fn a_serial_frame_has_its_header_and_every_led() {
        for (count, header) in [
            (1, [65, 100, 97, 0, 0, 85]),
            (17, [65, 100, 97, 0, 16, 69]),
            (129, [65, 100, 97, 0, 128, 213]),
            (65536, [65, 100, 97, 255, 255, 85]),
        ] {
            let rgb: Vec<u8> = (0..count * 3).map(|i| (i * 79) as u8).collect();
            let frame = pack_serial(b"Ada", &rgb, Color::RGB, 0);
            assert_eq!(&frame[..6], &header);
            assert_eq!(&frame[6..], rgb);

            let color = Color::new("BRG", Some("brighter")).unwrap();
            let frame = pack_serial(b"Ada", &rgb, color, 7);
            assert_eq!(&frame[..6], &header);
            assert!(frame.capacity() >= frame.len() + 7);
            for (sent, led) in frame[6..].chunks(4).zip(rgb.chunks(3)) {
                let white = *led.iter().min().unwrap();
                assert_eq!(sent, [led[2], led[0], led[1], white]);
            }
        }
    }

    #[test]
    fn bulk_packing_matches_all_offsets_and_tails() {
        for pixels in [
            1, 2, 3, 4, 5, 7, 8, 15, 16, 17, 31, 32, 33, 63, 64, 65, 127, 128, 129, 170, 171, 1024,
        ] {
            for offset in 0..32 {
                let source: Vec<u8> = (0..pixels * 3 + offset).map(|i| (i * 79) as u8).collect();
                let rgb = &source[offset..];
                assert_eq!(
                    pack_openrgb(rgb, pixels, 0x12345678),
                    pack_openrgb_reference(rgb, pixels, 0x12345678)
                );
                assert_eq!(
                    pack_openrgb_bulk(rgb, pixels, 0x12345678),
                    pack_openrgb_reference(rgb, pixels, 0x12345678)
                );
            }
        }
    }

    #[test]
    #[ignore = "bounded stage timing, run separately from correctness tests"]
    fn benchmark_vendor_stages() {
        for pixels in [10, 30, 170, 255, 1024, 50000] {
            let input: Vec<u8> = (0..pixels * 3).map(|i| i as u8).collect();
            let floats: Vec<f64> = input.iter().map(|&x| x as f64 + 0.25).collect();
            let mut converted = vec![0; input.len()];
            let color = Color::new("BRG", None).unwrap();
            let repeats = if pixels < 1024 { 10000 } else { 1000 };
            for trial in 0..7 {
                for operation in if trial % 2 == 0 {
                    [0, 1, 2, 3, 4]
                } else {
                    [4, 3, 2, 1, 0]
                } {
                    if (operation == 3 && pixels > 255)
                        || (operation == 4 && pixels > hue::MOST_CHANNELS)
                    {
                        continue;
                    }
                    let ids: Vec<u8> = (0..pixels.min(hue::MOST_CHANNELS))
                        .map(|i| i as u8)
                        .collect();
                    let id = b"12345678-1234-1234-1234-123456789abc";
                    let layout = HueLayout::new(id, &ids, 0).unwrap();
                    let started = Instant::now();
                    for _ in 0..repeats {
                        match operation {
                            0 => {
                                crate::convert::to_bytes(
                                    black_box(&floats),
                                    black_box(&mut converted),
                                )
                                .unwrap();
                            }
                            1 => {
                                black_box(pack_serial(b"Ada", black_box(&input), color, 0));
                            }
                            2 => {
                                black_box(pack_openrgb(black_box(&input), pixels, 0));
                            }
                            3 => {
                                black_box(pack_govee(black_box(&input), pixels, false));
                            }
                            _ => {
                                black_box(layout.pack(black_box(&input)));
                            }
                        }
                    }
                    println!(
                        "vendor-stage pixels={pixels} operation={operation} trial={trial} ns={}",
                        started.elapsed().as_nanos() / repeats
                    );
                }
            }
        }
    }
}
