//! Python with the library's extension built into it, so that one sanitizer sees both sides of
//! every call. Python and NumPy themselves are as they come, without the sanitizer.
use pyo3::{
    exceptions::PyValueError,
    ffi,
    prelude::*,
    types::{PyBytes, PyDict},
};
use std::{
    ffi::{CString, c_int},
    ptr,
};

use crate::_native;

/// A buffer whose fields don't fit each other, as an exporter written in C can have them. Only
/// what nobody could survive is right: the memory is there, and as long as `len` says.
#[pyclass(frozen)]
struct Exporter {
    memory: Box<[u64]>,
    offset: usize,
    len: usize,
    itemsize: isize,
    format: Option<CString>,
    shape: Box<[isize]>,
    strides: Box<[isize]>,
    suboffsets: Option<Box<[isize]>>,
}
#[pymethods]
impl Exporter {
    #[new]
    fn new(
        levels: &[u8],
        offset: usize,
        itemsize: isize,
        format: Option<CString>,
        shape: Vec<isize>,
        strides: Vec<isize>,
        suboffsets: Option<Vec<isize>>,
    ) -> PyResult<Self> {
        let dimensions = shape.len();
        if strides.len() != dimensions
            || suboffsets.as_ref().is_some_and(|s| s.len() != dimensions)
            || offset > 7
        {
            return Err(PyValueError::new_err("not even a lie"));
        }
        // One element more than needed, for the offset.
        let mut memory = vec![0_u64; levels.len() / 8 + 2].into_boxed_slice();
        for (at, level) in levels.iter().enumerate() {
            let at = at + offset;
            memory[at / 8] |= u64::from(*level) << (at % 8 * 8);
        }
        Ok(Self {
            memory,
            offset,
            len: levels.len(),
            itemsize,
            format,
            shape: shape.into(),
            strides: strides.into(),
            suboffsets: suboffsets.map(Into::into),
        })
    }
    /// # Safety
    /// Python calls it with a view to fill.
    unsafe fn __getbuffer__(slf: Bound<'_, Self>, view: *mut ffi::Py_buffer, _flags: c_int) {
        let this = slf.get();
        let pointer = |values: &[isize]| values.as_ptr().cast_mut();
        // SAFETY: the view is valid for a write. All it points to belongs to this object,
        // which never changes, and which `obj` keeps alive.
        unsafe {
            view.write(ffi::Py_buffer {
                buf: this
                    .memory
                    .as_ptr()
                    .cast_mut()
                    .cast::<u8>()
                    .add(this.offset)
                    .cast(),
                obj: slf.clone().into_any().into_ptr(),
                len: this.len as isize,
                itemsize: this.itemsize,
                readonly: 1,
                ndim: this.shape.len() as c_int,
                format: this
                    .format
                    .as_ref()
                    .map_or(ptr::null_mut(), |f| f.as_ptr().cast_mut()),
                shape: pointer(&this.shape),
                strides: pointer(&this.strides),
                suboffsets: this.suboffsets.as_deref().map_or(ptr::null_mut(), pointer),
                internal: ptr::null_mut(),
            });
        }
    }
}

/// The module calls.py in a Python that has the extension built in.
pub struct Calls(Py<PyModule>);
impl Calls {
    /// Starts Python. Only once in a program.
    pub fn start() -> Self {
        pyo3::append_to_inittab!(_native);
        Python::initialize();
        Python::attach(|py| match calls(py) {
            Ok(calls) => Self(calls.unbind()),
            Err(error) => end(py, &error),
        })
    }
    /// One input of the fuzzer. A finding ends the program.
    pub fn run(&self, data: &[u8]) {
        Python::attach(|py| {
            // Also a Rust panic comes as an exception, of a kind of its own.
            if let Err(error) = self.0.call_method1(py, "run", (PyBytes::new(py, data),)) {
                end(py, &error);
            }
        });
    }
    /// The program `calls.py` with these arguments.
    pub fn main(&self, arguments: Vec<String>) {
        Python::attach(|py| {
            if let Err(error) = self.0.call_method1(py, "main", (arguments,)) {
                end(py, &error);
            }
        });
    }
}

fn end(py: Python<'_>, error: &PyErr) -> ! {
    error.print(py);
    std::process::abort()
}

/// Makes `import led_protocols` take this checkout's Python files and the extension.
fn calls(py: Python<'_>) -> PyResult<Bound<'_, PyModule>> {
    let globals = PyDict::new(py);
    globals.set_item("root", concat!(env!("CARGO_MANIFEST_DIR"), "/../../.."))?;
    py.run(
        cr#"
import os, sys
site = os.environ.get("FUZZ_SITE_PACKAGES")
if site:
    sys.path.append(site)
sys.path[:0] = [root + "/src", root + "/native/fuzz/python"]
import _native
sys.modules["led_protocols._native"] = _native
import led_protocols
led_protocols._native = _native
"#,
        Some(&globals),
        None,
    )?;
    let calls = py.import("calls")?;
    calls.add_class::<Exporter>()?;
    Ok(calls)
}
