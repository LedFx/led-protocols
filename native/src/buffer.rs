//! Owned channel snapshots and two reusable packet banks. No transport policy.
use crate::color::Color;
use crate::convert::to_bytes;
use pyo3::buffer::PyBuffer;
use pyo3::exceptions::PyValueError;
use pyo3::prelude::*;
use pyo3::types::PyMemoryView;

pub type Span = (usize, usize, usize, usize);

#[derive(Clone, Copy)]
pub enum NumericPolicy {
    Strict,
    Wrap,
    Clip,
}

/// The channels of one frame: an owned copy of the caller's, and the bytes to send. Each
/// buffer is as long as a frame, and as a boxed slice it never grows or moves.
pub struct Levels {
    policy: NumericPolicy,
    color: Color,
    bytes: Box<[u8]>,
    floats: Box<[f32]>,
    doubles: Box<[f64]>,
    /// The floats as bytes.
    channels: Box<[u8]>,
    /// The bytes in the color order, with white. Empty while the color changes nothing.
    colored: Box<[u8]>,
}

impl Levels {
    pub fn new(count: usize, policy: NumericPolicy, color: Color) -> Result<Self, &'static str> {
        let colored = if color == Color::RGB {
            0
        } else {
            color.sent_count(count)?
        };
        Ok(Self {
            policy,
            color,
            bytes: vec![0; count].into(),
            floats: vec![0.0; count].into(),
            doubles: vec![0.0; count].into(),
            channels: vec![0; count].into(),
            colored: vec![0; colored].into(),
        })
    }

    /// How many bytes `convert` gives.
    fn sent_count(&self) -> usize {
        if self.color == Color::RGB {
            self.bytes.len()
        } else {
            self.colored.len()
        }
    }

    /// Validate and convert a snapshot of `kind` into the bytes to send. Scratch may
    /// change on failure, so nothing may read it then.
    pub fn convert(&mut self, kind: u8) -> Result<&[u8], &'static str> {
        // For OPC. E1.31 and DDP raise a ValueError for every invalid level.
        let names_infinity = matches!(self.policy, NumericPolicy::Clip);
        let bytes = &mut self.channels;
        let channels = match kind {
            0 => &self.bytes,
            1 => {
                to_bytes(self.policy, &self.floats, bytes, names_infinity)?;
                &self.channels
            }
            2 => {
                to_bytes(self.policy, &self.doubles, bytes, names_infinity)?;
                &self.channels
            }
            _ => return Err("unsupported snapshot kind"),
        };
        if self.color == Color::RGB {
            return Ok(channels);
        }
        self.color.apply(channels, &mut self.colored);
        Ok(&self.colored)
    }

    /// Copy once, attached, from an owning built-in memoryview acquired before
    /// locking. Typed exports of this view cannot call the original exporter:
    /// the owning view outlives all temporary PyBuffers, so their release cannot
    /// release its underlying export. No typed PyBuffer survives this method.
    pub fn snapshot(&mut self, py: Python<'_>, view: &Bound<'_, PyMemoryView>) -> PyResult<u8> {
        let frame = view.as_any();
        let kind;
        if let Ok(buffer) = PyBuffer::<u8>::get(frame) {
            if !buffer.is_c_contiguous() {
                return Err(PyValueError::new_err("noncontiguous frame"));
            }
            buffer.copy_to_slice(py, &mut self.bytes)?;
            kind = 0;
        } else if let Ok(buffer) = PyBuffer::<f32>::get(frame) {
            if !buffer.is_c_contiguous() {
                return Err(PyValueError::new_err("noncontiguous frame"));
            }
            buffer.copy_to_slice(py, &mut self.floats)?;
            kind = 1;
        } else {
            let buffer = PyBuffer::<f64>::get(frame)?;
            if !buffer.is_c_contiguous() {
                return Err(PyValueError::new_err("noncontiguous frame"));
            }
            buffer.copy_to_slice(py, &mut self.doubles)?;
            kind = 2;
        }
        Ok(kind)
    }
}

pub struct Banks {
    levels: Levels,
    payload_offset: usize,
    pub committed: Vec<Vec<u8>>,
    pub staging: Vec<Vec<u8>>,
    pub spans: Vec<Span>,
}

impl Banks {
    pub fn with_policy(
        templates: Vec<Vec<u8>>,
        spans: Vec<Span>,
        count: usize,
        payload_offset: usize,
        policy: NumericPolicy,
    ) -> Result<Self, &'static str> {
        let levels = Levels::new(count, policy, Color::RGB)?;
        Self::with_levels(templates, spans, levels, payload_offset)
    }

    pub fn with_levels(
        templates: Vec<Vec<u8>>,
        spans: Vec<Span>,
        levels: Levels,
        payload_offset: usize,
    ) -> Result<Self, &'static str> {
        let count = levels.sent_count();
        if count == 0 || templates.is_empty() {
            return Err("invalid templates or channel count");
        }
        let mut covered = 0;
        for &(packet, input, slot, len) in &spans {
            if packet >= templates.len()
                || input != covered
                || len == 0
                || slot
                    .checked_add(len)
                    .is_none_or(|end| end > templates[packet].len().saturating_sub(payload_offset))
                || input.checked_add(len).is_none_or(|end| end > count)
            {
                return Err("invalid channel span");
            }
            covered += len;
        }
        if covered != count {
            return Err("incomplete channel spans");
        }
        Ok(Self {
            levels,
            payload_offset,
            staging: templates.clone(),
            committed: templates,
            spans,
        })
    }

    /// Convert before touching staging, then scatter channels.
    /// Both banks preserve their original non-driven slots. Transport can stamp staging
    /// in place, send it by reference, and commit only after successful delivery.
    pub fn prepare(&mut self, kind: u8) -> Result<(), &'static str> {
        let channels = self.levels.convert(kind)?;
        for &(packet, input, slot, len) in &self.spans {
            self.staging[packet][self.payload_offset + slot..self.payload_offset + slot + len]
                .copy_from_slice(&channels[input..input + len]);
        }
        Ok(())
    }

    /// See Levels::snapshot.
    pub fn snapshot_input(
        &mut self,
        py: Python<'_>,
        view: &Bound<'_, PyMemoryView>,
    ) -> PyResult<u8> {
        self.levels.snapshot(py, view)
    }

    #[cfg(test)]
    pub(crate) fn test_bytes(&mut self, bytes: &[u8]) {
        self.levels.bytes.copy_from_slice(bytes);
    }

    pub fn commit(&mut self) {
        std::mem::swap(&mut self.committed, &mut self.staging);
    }
}

#[cfg(test)]
#[path = "../tests/buffer.rs"]
mod tests;

#[cfg(test)]
pub(crate) fn test_allocation_count() -> usize {
    tests::allocation_count()
}
