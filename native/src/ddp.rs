//! Whole-frame DDP/OPC engine sharing owned banks and deadline UDP transport.
use crate::buffer::{Banks, Levels, NumericPolicy};
use crate::color::{Color, White};
use crate::destination::SocketDestination;
use crate::input::Input;
use crate::output::{Output, lock};
use crate::pace::{self, Sends};
use crate::transport::{DatagramTransport, LetGo, Transport, TransportInfo, send_error};
use pyo3::{
    exceptions::{PyOverflowError, PyValueError},
    prelude::*,
};
use std::{io, sync::Mutex};

/// The data types of the DDP specification: bits 3-5 name the colors, and 3 in the
/// lower bits is eight bits for each channel.
const RGB: u8 = 0b00_001_011;
const RGBW: u8 = 0b00_011_011;

fn banks(count: usize, id: u8, color: Color) -> Result<Banks, &'static str> {
    let sent = color.sent_count(count)?;
    if sent == 0 || sent > u32::MAX as usize || id == 0 {
        return Err("invalid DDP channel count or destination ID");
    }
    let data_type = if color.white == White::None {
        RGB
    } else {
        RGBW
    };
    let mut templates = Vec::new();
    let mut spans = Vec::new();
    // 1440 bytes are whole LEDs, with three channels and with four.
    for start in (0..sent).step_by(1440) {
        let len = (sent - start).min(1440);
        let mut p = vec![0; 10 + len];
        p[0] = if start + len == sent { 0x41 } else { 0x40 };
        p[2] = data_type;
        p[3] = id;
        p[4..8].copy_from_slice(&(start as u32).to_be_bytes());
        p[8..10].copy_from_slice(&(len as u16).to_be_bytes());
        spans.push((templates.len(), start, 0, len));
        templates.push(p);
    }
    let levels = Levels::new(count, NumericPolicy::Wrap, color)?;
    Banks::with_levels(templates, spans, levels, 10)
}

struct State<T: DatagramTransport> {
    banks: Banks,
    output: Output<T>,
    ddp: bool,
    sequence: u8,
}
impl<T: DatagramTransport> State<T> {
    fn send(&mut self, kind: u8) -> io::Result<()> {
        self.banks
            .prepare(kind)
            .map_err(|e| io::Error::new(io::ErrorKind::InvalidInput, e))?;
        if self.ddp {
            self.sequence = self.sequence % 15 + 1;
            for packet in &mut self.banks.staging {
                packet[1] = self.sequence;
            }
        }
        self.output.send_frame(&self.banks.staging)?;
        self.banks.commit();
        Ok(())
    }
}

impl Sends for State<Transport> {
    fn keep_gil(&mut self, let_go: Option<LetGo>) {
        self.output.transport.keep_gil(let_go);
    }
}

#[pyclass]
pub struct PacketEngine {
    inner: Mutex<State<Transport>>,
    /// Channels of a frame, and in a row of an array: DDP takes any shape.
    channels: usize,
    each: Option<usize>,
}
impl PacketEngine {
    fn send_input(&self, py: Python<'_>, input: Input) -> PyResult<()> {
        let result = {
            let mut s = lock(py, &self.inner)?;
            s.output.check_open()?;
            let kind = s.banks.snapshot_input(py, &input)?;
            let s = &mut *s;
            pace::work(py, s, self.channels, |s| s.send(kind))
        };
        drop(input);
        result.map_err(|e| {
            if e.to_string() == "infinite channel level" {
                PyOverflowError::new_err(e.to_string())
            } else {
                send_error(e)
            }
        })
    }
}
#[pymethods]
impl PacketEngine {
    fn _test_hold_lock(
        &self,
        py: Python<'_>,
        gate: &crate::test_gate::TestLockGate,
    ) -> PyResult<()> {
        gate.hold_lock(py, &self.inner)
    }

    #[new]
    #[pyo3(signature=(protocol,count,destination,identifier,mode="socket",backend="batched",batch_size=64,override_destination=None,rgb_order="RGB",white_mode="None"))]
    #[allow(clippy::too_many_arguments)]
    fn new(
        protocol: &str,
        count: usize,
        destination: SocketDestination,
        identifier: u8,
        mode: &str,
        backend: &str,
        batch_size: usize,
        override_destination: Option<SocketDestination>,
        rgb_order: &str,
        white_mode: &str,
    ) -> PyResult<Self> {
        let color = Color::new(rgb_order, white_mode).map_err(PyValueError::new_err)?;
        let (channels, each) = match protocol {
            "opc" => (count.saturating_mul(3), Some(3)),
            _ => (count, None),
        };
        let banks = match protocol {
            "ddp" => banks(count, identifier, color),
            "opc" => crate::opc::banks(count, identifier),
            _ => return Err(PyValueError::new_err("invalid protocol")),
        }
        .map_err(PyValueError::new_err)?;
        let receiver = destination.receiver(override_destination)?;
        let output = Output::open(receiver, mode, backend, batch_size)?;
        Ok(Self {
            inner: Mutex::new(State {
                banks,
                output,
                ddp: protocol == "ddp",
                sequence: 1,
            }),
            channels,
            each,
        })
    }
    /// Send a frame as `Input::common` takes it. False for another: nothing was done.
    fn send_common(&self, py: Python<'_>, frame: &Bound<'_, PyAny>) -> PyResult<bool> {
        let Some((input, _)) = Input::common(frame, self.channels, self.each) else {
            return Ok(false);
        };
        self.send_input(py, input).and(Ok(true))
    }
    fn send(&self, py: Python<'_>, frame: &Bound<'_, PyAny>) -> PyResult<()> {
        self.send_input(py, Input::new(frame)?)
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
    fn captures(&self, py: Python<'_>) -> PyResult<Vec<(Vec<u8>, String)>> {
        Ok(lock(py, &self.inner)?.output.transport.captures())
    }
    fn transport_info(&self, py: Python<'_>) -> PyResult<TransportInfo> {
        Ok(lock(py, &self.inner)?.output.transport.info())
    }
    fn committed_copy(&self, py: Python<'_>) -> PyResult<Vec<Vec<u8>>> {
        Ok(lock(py, &self.inner)?.banks.committed.clone())
    }
}

#[cfg(test)]
#[path = "../tests/ddp.rs"]
mod tests;
