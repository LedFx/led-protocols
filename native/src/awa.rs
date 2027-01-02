//! AWA, the serial protocol of HyperSerial: Adalight's frame with check bytes after it.
use crate::{
    check_bytes::check_bytes,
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
    let color = Color::new(order, white).map_err(PyValueError::new_err)?;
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
