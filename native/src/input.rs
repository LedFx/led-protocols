//! The caller's frame, while an engine copies it.
use crate::output::{lock, poisoned};
use pyo3::{
    buffer::{Element, PyUntypedBuffer},
    exceptions::PyValueError,
    prelude::*,
    sync::PyOnceLock,
    types::{PyByteArray, PyBytes, PyMemoryView, PyType},
};
use std::sync::{Mutex, MutexGuard, TryLockError};

/// The buffer of a frame. Its exporter is called when this is made and when it is released,
/// and may call the engine again: do both without the engine's lock. A copy calls nobody.
pub struct Input<'a, 'py> {
    frame: &'a Bound<'py, PyAny>,
    buffer: PyUntypedBuffer,
    /// The kind of a plain frame, whose levels are then aligned and without gaps.
    plain: Option<u8>,
}
impl<'a, 'py> Input<'a, 'py> {
    pub fn new(frame: &'a Bound<'py, PyAny>) -> PyResult<Self> {
        let buffer = PyUntypedBuffer::get(frame)?;
        Ok(Self {
            frame,
            buffer,
            plain: None,
        })
    }

    /// Lock an engine's state for a copy of this frame. Python goes on during a wait, and
    /// NumPy's `resize(refcheck=False)` then gives the levels another place although we have
    /// the buffer. So after a wait look at the frame again. With a GIL no other thread comes
    /// in between that and the copy.
    #[inline]
    pub fn lock<'s, S>(
        &mut self,
        py: Python<'_>,
        state: &'s Mutex<S>,
    ) -> PyResult<MutexGuard<'s, S>> {
        match state.try_lock() {
            Ok(guard) => Ok(guard),
            Err(TryLockError::Poisoned(error)) => Err(poisoned(error)),
            Err(TryLockError::WouldBlock) => {
                let guard = lock(py, state)?;
                self.look_again()?;
                Ok(guard)
            }
        }
    }

    /// With the lock held, so only for the classes of `plain`: they export a buffer, and take
    /// it back, without running Python. Another class may send with this engine in its
    /// exporter. To look before the lock and then try to get it at once is no way out: with
    /// several threads on one sender others were faster, and one send took seconds.
    #[cold]
    fn look_again(&mut self) -> PyResult<()> {
        if is_array(self.frame).is_none() {
            return Ok(());
        }
        let now = match Self::plain(self.frame) {
            Some((input, ..)) => input,
            None => Self::new(self.frame)?,
        };
        let same = now.kind() == self.kind() && now.buffer.len_bytes() == self.buffer.len_bytes();
        *self = now;
        if same {
            Ok(())
        } else {
            Err(PyValueError::new_err("the frame changed during its send"))
        }
    }

    /// Give the buffer back. To drop it does the same, but has to look for the GIL first.
    pub fn release(self, py: Python<'_>) {
        self.buffer.release(py);
    }

    /// A frame that needs no conversion in Python: a contiguous array of NumPy's own class
    /// with uint8, float32 or float64, or a buffer of bytes. Also its kind, and whether it
    /// is an array. None for all others, valid or not: Python looks at them.
    fn plain(frame: &'a Bound<'py, PyAny>) -> Option<(Self, u8, bool)> {
        let is_array = is_array(frame)?;
        let mut input = Self::new(frame).ok()?;
        let buffer = &input.buffer;
        // Python refuses what PyO3 takes too: the chars of memoryview.cast("c"), and "@B".
        let kind = match (buffer.format().to_bytes(), buffer.item_size()) {
            (b"B", 1) => 0,
            (b"f", 4) if is_array => 1,
            (b"d", 8) if is_array => 2,
            _ => return None,
        };
        let aligned = buffer.buf_ptr().addr().is_multiple_of(buffer.item_size());
        if !aligned || !buffer.is_c_contiguous() {
            return None;
        }
        input.plain = Some(kind);
        Some((input, kind, is_array))
    }

    /// A plain frame with `channels` levels, and its kind. With `each` an array has to have
    /// a row of so many for each LED. None for all others.
    pub fn common(
        frame: &'a Bound<'py, PyAny>,
        channels: usize,
        each: Option<usize>,
    ) -> Option<(Self, u8)> {
        let (input, kind, is_array) = Self::plain(frame)?;
        let shaped = match each {
            Some(each) if is_array => *input.buffer.shape() == [channels / each, each],
            _ => true,
        };
        (shaped && input.buffer.item_count() == channels).then_some((input, kind))
    }

    /// How many levels it has.
    pub fn len(&self) -> usize {
        self.buffer.item_count()
    }

    /// 0 for bytes, 1 for float32, 2 for float64, each aligned and in the computer's order.
    pub fn kind(&self) -> Option<u8> {
        if self.plain.is_some() {
            return self.plain;
        }
        // By the size first: a refusal makes an error with a message.
        match self.buffer.item_size() {
            1 => self.buffer.as_typed::<u8>().is_ok().then_some(0),
            4 => self.buffer.as_typed::<f32>().is_ok().then_some(1),
            8 => self.buffer.as_typed::<f64>().is_ok().then_some(2),
            _ => None,
        }
    }

    pub fn copy<T: Element>(&self, py: Python<'_>, output: &mut [T]) -> PyResult<()> {
        if self.plain.is_some()
            && size_of::<T>() == self.buffer.item_size()
            && size_of_val(output) == self.buffer.len_bytes()
        {
            let levels = self.buffer.buf_ptr().cast_const().cast::<T>();
            // SAFETY: `plain` found as many elements of this size as the output has, aligned
            // and without gaps. T is a number, and any bytes are one: callers take it from
            // kind(). The exporter keeps them until the buffer is released. The output is ours,
            // so the two don't overlap. Another thread may write the levels meanwhile. Rust
            // has no word for that, but no level is used as an index or a length, so it can
            // only mix old and new ones.
            unsafe { levels.copy_to_nonoverlapping(output.as_mut_ptr(), output.len()) };
            return Ok(());
        }
        let buffer = self.buffer.as_typed::<T>()?;
        if !buffer.is_c_contiguous() {
            return Err(PyValueError::new_err("noncontiguous frame"));
        }
        buffer.copy_to_slice(py, output)
    }
}

/// Whether it is an array, for what has NumPy's own class or one of Python's for bytes.
#[inline]
fn is_array(frame: &Bound<'_, PyAny>) -> Option<bool> {
    let is_array = frame.get_type().is(ndarray(frame.py())?);
    (is_array
        || frame.is_exact_instance_of::<PyBytes>()
        || frame.is_exact_instance_of::<PyByteArray>()
        || frame.is_exact_instance_of::<PyMemoryView>())
    .then_some(is_array)
}

/// NumPy's array class itself: a subclass may have its own idea of a shape or a buffer.
fn ndarray<'py>(py: Python<'py>) -> Option<&'py Bound<'py, PyType>> {
    static NDARRAY: PyOnceLock<Py<PyType>> = PyOnceLock::new();
    NDARRAY.import(py, "numpy", "ndarray").ok()
}

/// The kind of a plain frame and how many LEDs it has, each with so many channels. None for
/// all others, and with no LED or more than `limit`.
#[pyfunction]
pub fn common_pixels(
    frame: &Bound<'_, PyAny>,
    channels: usize,
    limit: usize,
) -> Option<(u8, usize)> {
    let (input, kind, is_array) = Input::plain(frame)?;
    let levels = input.buffer.item_count();
    let count = levels.checked_div(channels)?;
    let shaped = if is_array {
        *input.buffer.shape() == [count, channels]
    } else {
        count * channels == levels
    };
    (shaped && (1..=limit).contains(&count)).then_some((kind, count))
}
