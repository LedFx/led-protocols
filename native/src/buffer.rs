//! Owned channel snapshots and two reusable packet banks. No transport policy.
use crate::color::Color;
use crate::convert::to_bytes;
use crate::input::Input;
use pyo3::prelude::*;

pub type Span = (usize, usize, usize, usize);

/// The channels of one frame: an owned copy of the caller's, and the bytes to send. Each
/// buffer is as long as a frame, and as a boxed slice it never grows or moves.
pub struct Levels {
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
    pub fn new(count: usize, color: Color) -> Result<Self, &'static str> {
        let colored = if color.keeps_frame() {
            0
        } else {
            color.sent_count(count)?
        };
        Ok(Self {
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
        if self.color.keeps_frame() {
            self.bytes.len()
        } else {
            self.colored.len()
        }
    }

    /// Validate and convert a snapshot of `kind` into the bytes to send. Scratch may
    /// change on failure, so nothing may read it then.
    pub fn convert(&mut self, kind: u8) -> Result<&[u8], &'static str> {
        let bytes = &mut self.channels;
        let channels = match kind {
            0 => &self.bytes,
            1 => {
                to_bytes(&self.floats, bytes)?;
                &self.channels
            }
            2 => {
                to_bytes(&self.doubles, bytes)?;
                &self.channels
            }
            _ => return Err("unsupported snapshot kind"),
        };
        if self.color.keeps_frame() {
            return Ok(channels);
        }
        self.color.apply(channels, &mut self.colored);
        Ok(&self.colored)
    }

    /// Copy a frame and say which kind it is, as `convert` takes it.
    pub fn snapshot(&mut self, py: Python<'_>, input: &Input) -> PyResult<u8> {
        let kind = input.kind().unwrap_or(2);
        match kind {
            0 => input.copy(py, &mut self.bytes)?,
            1 => input.copy(py, &mut self.floats)?,
            _ => input.copy(py, &mut self.doubles)?,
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
    /// For a light that takes red, green and blue as they come.
    pub fn new(
        templates: Vec<Vec<u8>>,
        spans: Vec<Span>,
        count: usize,
        payload_offset: usize,
    ) -> Result<Self, &'static str> {
        let levels = Levels::new(count, Color::RGB)?;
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

    /// Every channel of the next picture at 0.
    pub fn darken(&mut self) {
        for &(packet, _, slot, len) in &self.spans {
            let start = self.payload_offset + slot;
            self.staging[packet][start..start + len].fill(0);
        }
    }

    /// See Levels::snapshot.
    pub fn snapshot_input(&mut self, py: Python<'_>, input: &Input) -> PyResult<u8> {
        self.levels.snapshot(py, input)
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

#[cfg(test)]
pub(crate) fn test_freed_with(secret: [u8; 16], call: impl FnOnce()) -> usize {
    tests::freed_with(secret, call)
}
