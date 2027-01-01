//! Nanoleaf's single-datagram UDP output. REST/HTTP session control stays outside.
use crate::{
    buffer::{Banks, NumericPolicy},
    destination::SocketDestination,
    output::{Output, lock},
    transport::{DatagramTransport, Transport, TransportInfo, send_error},
};
use pyo3::{exceptions::PyValueError, prelude::*, types::PyMemoryView};
use std::{io, sync::Mutex};

/// The panel layouts the sender accepts: 1..=255 u8 IDs for version 1,
/// 1..=8188 u16 IDs for version 2, every ID unique.
pub(crate) fn check_layout(version: u8, ids: &[u16]) -> Result<(), &'static str> {
    let limit = match version {
        1 => 255,
        2 => 8188,
        _ => return Err("invalid Nanoleaf version"),
    };
    if ids.is_empty()
        || ids.len() > limit
        || (version == 1 && ids.iter().any(|id| *id > 255))
        || ids.iter().enumerate().any(|(i, id)| ids[..i].contains(id))
    {
        return Err("invalid Nanoleaf panel layout");
    }
    Ok(())
}

fn banks(version: u8, ids: &[u16]) -> Result<Banks, &'static str> {
    check_layout(version, ids)?;
    let mut packet = if version == 1 {
        vec![ids.len() as u8]
    } else {
        (ids.len() as u16).to_be_bytes().to_vec()
    };
    let mut spans = Vec::with_capacity(ids.len());
    for (i, id) in ids.iter().enumerate() {
        let rgb = packet.len() + 2;
        if version == 1 {
            packet.extend_from_slice(&[*id as u8, 1, 0, 0, 0, 0, 1]);
        } else {
            packet.extend_from_slice(&id.to_be_bytes());
            packet.extend_from_slice(&[0, 0, 0, 0, 0, 0]);
        }
        spans.push((0, i * 3, rgb, 3));
    }
    Banks::with_policy(vec![packet], spans, ids.len() * 3, 0, NumericPolicy::Clip)
}

struct State<T: DatagramTransport> {
    banks: Banks,
    output: Output<T>,
}
impl<T: DatagramTransport> State<T> {
    fn send(&mut self, kind: u8) -> io::Result<()> {
        self.banks
            .prepare(kind)
            .map_err(|e| io::Error::new(io::ErrorKind::InvalidInput, e))?;
        self.output.send_frame(&self.banks.staging)?;
        self.banks.commit();
        Ok(())
    }
}

#[pyclass]
pub struct NanoleafEngine {
    inner: Mutex<State<Transport>>,
}
#[pymethods]
impl NanoleafEngine {
    #[new]
    #[pyo3(signature=(destination, version, ids, mode="socket"))]
    fn new(
        destination: SocketDestination,
        version: u8,
        ids: Vec<u16>,
        mode: &str,
    ) -> PyResult<Self> {
        let banks = banks(version, &ids).map_err(PyValueError::new_err)?;
        let output = Output::open(destination.receiver(None)?, mode, "portable", 1)?;
        Ok(Self {
            inner: Mutex::new(State { banks, output }),
        })
    }
    fn send(&self, py: Python<'_>, frame: &Bound<'_, PyAny>) -> PyResult<()> {
        let view = PyMemoryView::from(frame)?;
        let result = {
            let mut state = lock(py, &self.inner)?;
            state.output.check_open()?;
            let kind = state.banks.snapshot_input(py, &view)?;
            let state = &mut *state;
            py.detach(|| state.send(kind))
        };
        drop(view);
        result.map_err(send_error)
    }
    fn close(&self, py: Python<'_>) -> PyResult<()> {
        let output = &mut lock(py, &self.inner)?.output;
        py.detach(|| output.close());
        Ok(())
    }
    #[getter]
    fn closed(&self, py: Python<'_>) -> PyResult<bool> {
        Ok(lock(py, &self.inner)?.output.closed)
    }
    fn counters(&self, py: Python<'_>) -> PyResult<(u64, u64, u64)> {
        Ok(lock(py, &self.inner)?.output.counters.all())
    }
    fn transport_info(&self, py: Python<'_>) -> PyResult<TransportInfo> {
        Ok(lock(py, &self.inner)?.output.transport.info())
    }
    fn captures(&self, py: Python<'_>) -> PyResult<Vec<(Vec<u8>, String)>> {
        Ok(lock(py, &self.inner)?.output.transport.captures())
    }
    fn committed_copy(&self, py: Python<'_>) -> PyResult<Vec<Vec<u8>>> {
        Ok(lock(py, &self.inner)?.banks.committed.clone())
    }
    fn _test_hold_lock(
        &self,
        py: Python<'_>,
        gate: &crate::test_gate::TestLockGate,
    ) -> PyResult<()> {
        gate.hold_lock(py, &self.inner)
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::{output::Counters, transport::Datagram};
    use std::time::{Duration, Instant};
    struct Refuse;
    impl DatagramTransport for Refuse {
        fn send_batch(&mut self, _: &[Datagram<'_>], deadline: Instant) -> io::Result<usize> {
            let left = deadline.saturating_duration_since(Instant::now());
            assert!(left <= Duration::from_millis(200) && left > Duration::ZERO);
            Ok(0)
        }
        fn close(&mut self) {}
    }
    #[test]
    fn rejected_datagram_does_not_commit_or_count_acceptance() {
        let mut state = State {
            banks: banks(1, &[7]).unwrap(),
            output: Output::new(Refuse, "127.0.0.1:60222".parse().unwrap()),
        };
        let committed = state.banks.committed.clone();
        assert_eq!(state.send(0).unwrap_err().kind(), io::ErrorKind::TimedOut);
        let counters = Counters {
            errors: 1,
            ..Counters::default()
        };
        assert_eq!(state.output.counters, counters);
        assert_eq!(state.banks.committed, committed);
    }
}
