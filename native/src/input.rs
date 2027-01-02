//! The caller's frame, while an engine copies it.
use pyo3::{
    buffer::{Element, PyUntypedBuffer},
    exceptions::PyValueError,
    prelude::*,
    sync::PyOnceLock,
    types::{PyByteArray, PyBytes, PyMemoryView, PyType},
};

/// The buffer of a frame. Its exporter is called when this is made and when it is dropped,
/// and may call the engine again: do both without the engine's lock. A copy calls nobody.
pub struct Input(PyUntypedBuffer);
impl Input {
    pub fn new(frame: &Bound<'_, PyAny>) -> PyResult<Self> {
        PyUntypedBuffer::get(frame).map(Self)
    }

    /// A frame that needs no conversion in Python: a contiguous array of NumPy's own class
    /// with uint8, float32 or float64, or a buffer of bytes. Also its kind, and whether it
    /// is an array. None for all others, valid or not: Python looks at them.
    fn plain(frame: &Bound<'_, PyAny>) -> Option<(Self, u8, bool)> {
        let is_array = frame.get_type().is(ndarray(frame.py())?);
        if !is_array
            && !frame.is_exact_instance_of::<PyBytes>()
            && !frame.is_exact_instance_of::<PyByteArray>()
            && !frame.is_exact_instance_of::<PyMemoryView>()
        {
            return None;
        }
        let input = Self::new(frame).ok()?;
        let kind = input.kind()?;
        // Python refuses what PyO3 takes too: the chars of memoryview.cast("c"), and "@B".
        let format = [c"B", c"f", c"d"][usize::from(kind)];
        (input.0.format() == format && input.0.is_c_contiguous() && (is_array || kind == 0))
            .then_some((input, kind, is_array))
    }

    /// A plain frame with `channels` levels, and its kind. With `each` an array has to have
    /// a row of so many for each LED. None for all others.
    pub fn common(
        frame: &Bound<'_, PyAny>,
        channels: usize,
        each: Option<usize>,
    ) -> Option<(Self, u8)> {
        let (input, kind, is_array) = Self::plain(frame)?;
        let shaped = match each {
            Some(each) if is_array => *input.0.shape() == [channels / each, each],
            _ => true,
        };
        (shaped && input.0.item_count() == channels).then_some((input, kind))
    }

    /// How many levels it has.
    pub fn len(&self) -> usize {
        self.0.item_count()
    }

    /// 0 for bytes, 1 for float32, 2 for float64, each aligned and in the computer's order.
    pub fn kind(&self) -> Option<u8> {
        // By the size first: a refusal makes an error with a message.
        match self.0.item_size() {
            1 => self.0.as_typed::<u8>().is_ok().then_some(0),
            4 => self.0.as_typed::<f32>().is_ok().then_some(1),
            8 => self.0.as_typed::<f64>().is_ok().then_some(2),
            _ => None,
        }
    }

    pub fn copy<T: Element>(&self, py: Python<'_>, output: &mut [T]) -> PyResult<()> {
        let buffer = self.0.as_typed::<T>()?;
        if !buffer.is_c_contiguous() {
            return Err(PyValueError::new_err("noncontiguous frame"));
        }
        buffer.copy_to_slice(py, output)
    }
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
    let levels = input.0.item_count();
    let count = levels.checked_div(channels)?;
    let shaped = if is_array {
        *input.0.shape() == [count, channels]
    } else {
        count * channels == levels
    };
    (shaped && (1..=limit).contains(&count)).then_some((kind, count))
}
