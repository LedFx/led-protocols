//! The few names of PyO3 that the transport uses, so that its fuzzer needs no Python.
use std::sync::{LockResult, Mutex, MutexGuard};

#[derive(Debug)]
pub struct PyErr;
pub type PyResult<T> = Result<T, PyErr>;
pub struct Python<'py>(std::marker::PhantomData<&'py ()>);

pub mod exceptions {
    pub struct PyOSError;
    pub struct PyRuntimeError;
    pub struct PyValueError;
    macro_rules! new_err {
        ($($name:ident)*) => {$(
            impl $name {
                pub fn new_err<A: Send + Sync + 'static>(_: A) -> crate::PyErr {
                    crate::PyErr
                }
            }
        )*};
    }
    new_err!(PyOSError PyRuntimeError PyValueError);
}
pub mod prelude {
    pub use crate::{PyErr, PyResult, Python};
}
pub mod sync {
    pub use crate::MutexExt;
}
pub trait MutexExt<T> {
    fn lock_py_attached(&self, python: Python<'_>) -> LockResult<MutexGuard<'_, T>>;
}
impl<T> MutexExt<T> for Mutex<T> {
    fn lock_py_attached(&self, _: Python<'_>) -> LockResult<MutexGuard<'_, T>> {
        self.lock()
    }
}
