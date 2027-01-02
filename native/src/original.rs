//! A frame as it came, so that the next one can be compared with it exactly.
use crate::{change_mask, convert::to_bytes, input::Input};
use pyo3::{buffer::Element, exceptions::PyValueError, prelude::*};

#[derive(Default)]
pub struct Original {
    /// Which of the three has the levels: 0, 1 or 2.
    pub kind: u8,
    pub bytes: Vec<u8>,
    pub floats: Vec<f32>,
    pub doubles: Vec<f64>,
}
impl Original {
    pub fn snapshot(
        &mut self,
        py: Python<'_>,
        input: &Input,
        kind: u8,
        count: usize,
    ) -> PyResult<()> {
        fn copy<T: Element + Default>(
            py: Python<'_>,
            input: &Input,
            output: &mut Vec<T>,
            count: usize,
        ) -> PyResult<()> {
            output.resize(count, T::default());
            input.copy(py, output)
        }
        match kind {
            0 => copy(py, input, &mut self.bytes, count)?,
            1 => copy(py, input, &mut self.floats, count)?,
            2 => copy(py, input, &mut self.doubles, count)?,
            _ => return Err(PyValueError::new_err("invalid numeric kind")),
        }
        self.kind = kind;
        Ok(())
    }
    /// A level in a type that holds all three exactly.
    fn level(&self, i: usize) -> f64 {
        match self.kind {
            0 => self.bytes[i].into(),
            1 => self.floats[i].into(),
            _ => self.doubles[i],
        }
    }
    /// Whether all levels are equal. So a frame with NaN equals none.
    pub fn equals(&self, previous: &Self) -> bool {
        /// A block at a time: that runs as SIMD, and the first change ends it.
        fn equal<T: PartialEq>(a: &[T], b: &[T]) -> bool {
            let same =
                |a: &[T], b: &[T]| a.iter().zip(b).fold(true, |same, (a, b)| same & (a == b));
            a.len() == b.len() && a.chunks(64).zip(b.chunks(64)).all(|(a, b)| same(a, b))
        }
        if self.kind == previous.kind {
            return match self.kind {
                0 => self.bytes == previous.bytes,
                1 => equal(&self.floats, &previous.floats),
                _ => equal(&self.doubles, &previous.doubles),
            };
        }
        (0..self.len()).all(|i| self.level(i) == previous.level(i))
    }
    fn len(&self) -> usize {
        match self.kind {
            0 => self.bytes.len(),
            1 => self.floats.len(),
            _ => self.doubles.len(),
        }
    }
    /// Mark the LEDs that differ, and count them.
    pub fn changed(&self, previous: &Self, initialized: bool, mask: &mut [bool]) -> usize {
        if !initialized {
            mask.fill(true);
            return mask.len();
        }
        if self.kind == previous.kind {
            return match self.kind {
                0 => change_mask::scalar(&self.bytes, &previous.bytes, mask),
                1 => change_mask::scalar(&self.floats, &previous.floats, mask),
                _ => change_mask::compare(&self.doubles, &previous.doubles, mask),
            };
        }
        for (i, changed) in mask.iter_mut().enumerate() {
            *changed = (i * 3..i * 3 + 3).any(|j| self.level(j) != previous.level(j));
        }
        mask.iter().filter(|&&v| v).count()
    }
    /// The levels as bytes. An error may change them, so nothing may read them then.
    pub fn encode(&self, bytes: &mut [u8]) -> Result<(), &'static str> {
        match self.kind {
            0 => bytes.copy_from_slice(&self.bytes),
            1 => to_bytes(&self.floats, bytes)?,
            _ => to_bytes(&self.doubles, bytes)?,
        }
        Ok(())
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    /// The same levels in each kind.
    fn kinds(levels: [u8; 6]) -> [Original; 3] {
        [0, 1, 2].map(|kind| Original {
            kind,
            bytes: levels.to_vec(),
            floats: levels.map(f32::from).to_vec(),
            doubles: levels.map(f64::from).to_vec(),
        })
    }
    #[test]
    fn frames_of_two_kinds_are_compared_by_their_levels() {
        for before in &kinds([0, 1, 2, 3, 4, 255]) {
            for after in kinds([0, 1, 2, 3, 4, 255]) {
                let mut mask = [true; 2];
                assert_eq!(after.changed(before, true, &mut mask), 0);
                assert_eq!(mask, [false; 2]);
                assert!(after.equals(before));
            }
            for after in kinds([0, 1, 2, 3, 5, 255]) {
                let mut mask = [true; 2];
                assert_eq!(after.changed(before, true, &mut mask), 1);
                assert_eq!(mask, [false, true]);
                assert!(!after.equals(before));
            }
        }
    }
    #[test]
    fn one_change_anywhere_makes_a_frame_another() {
        for len in [1, 63, 64, 65, 200] {
            let frame = |kind| Original {
                kind,
                bytes: vec![7; len],
                floats: vec![7.5; len],
                doubles: vec![7.5; len],
            };
            for kind in 0..3 {
                assert!(frame(kind).equals(&frame(kind)));
                for at in [0, len / 2, len - 1] {
                    let mut after = frame(kind);
                    after.bytes[at] = 8;
                    after.floats[at] = 7.25;
                    after.doubles[at] = f64::NAN;
                    assert!(!after.equals(&frame(kind)), "{kind} {len} {at}");
                }
            }
        }
    }
    #[test]
    fn a_change_below_a_whole_level_is_one() {
        let [_, before, mut after] = kinds([0, 1, 2, 3, 4, 5]);
        after.doubles[0] = f64::MIN_POSITIVE;
        assert_eq!(after.changed(&before, true, &mut [false; 2]), 1);
        after.doubles[0] = -0.0;
        assert_eq!(after.changed(&before, true, &mut [false; 2]), 0);
    }
}
