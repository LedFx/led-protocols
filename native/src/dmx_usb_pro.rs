//! DMX USB Pro: a message with a whole universe for each port of a box. The caller
//! writes them to the serial port.
//! After Enttec's DMX USB Pro API 1.44.
use crate::{
    buffer::Levels,
    color::Color,
    input::Input,
    output::lock,
    pace::{self, Sends},
    test_gate::TestLockGate,
    universes::{Bank, Placement, Universes},
};
use pyo3::{
    exceptions::{PyRuntimeError, PyValueError},
    prelude::*,
    types::PyBytes,
};
use std::{
    net::{Ipv4Addr, SocketAddrV4},
    sync::{Arc, Mutex},
};

/// Where the levels begin in a message: after the start byte, the label, the length and
/// the DMX start code.
const LEVELS: usize = 5;
const CHANNELS: usize = 512;
/// The universes go to a serial port, not to an address.
const NOWHERE: SocketAddrV4 = SocketAddrV4::new(Ipv4Addr::UNSPECIFIED, 0);

struct Ports {
    /// A universe's number is its port, from 1.
    universes: Universes,
    /// The message of each port with all channels dark.
    dark: Vec<Vec<u8>>,
}
impl Ports {
    fn add(&mut self, port: u16, placement: Placement) -> Result<usize, &'static str> {
        let dark = usize::from(port)
            .checked_sub(1)
            .and_then(|i| self.dark.get(i))
            .ok_or("the box has no such port")?;
        if placement.universes != 1 {
            return Err("the light exceeds the 512 channels of its port");
        }
        self.universes
            .add(port, placement, vec![dark.clone()], &[NOWHERE])
    }
    /// The next picture. A port whose last light is gone is in it once more, dark.
    fn encode(&mut self) -> Vec<u8> {
        self.universes.stage();
        let (universes, messages) = self.universes.packets(Bank::Staging);
        let mut bytes = Vec::with_capacity(messages.iter().map(Vec::len).sum());
        for (universe, message) in universes.iter_mut().zip(messages) {
            if universe.live() || universe.left() {
                bytes.extend_from_slice(message);
            }
            universe.used = universe.live();
        }
        self.universes.commit();
        bytes
    }
    /// Every port that has lights, or may still show some, dark. The lights keep their
    /// levels for the next picture.
    fn blackout(&mut self) -> Vec<u8> {
        let mut bytes = Vec::new();
        for universe in self.universes.all() {
            if universe.taken() || universe.left() {
                bytes.extend_from_slice(&self.dark[usize::from(universe.number) - 1]);
            }
            universe.used = false;
        }
        bytes
    }
}

impl Sends for Ports {}

/// The ports of one box, and the lights that share them.
#[pyclass]
pub struct DmxUsbProEngine {
    inner: Arc<Mutex<Ports>>,
}
/// The channels of one light on a port of a `DmxUsbProEngine`.
#[pyclass]
pub struct DmxUsbProEnginePart {
    engine: Arc<Mutex<Ports>>,
    part: usize,
    levels: Mutex<Levels>,
    /// Levels in a frame, and for each LED.
    channels: usize,
    each: usize,
}
impl DmxUsbProEnginePart {
    fn fill_input(&self, py: Python<'_>, mut input: Input) -> PyResult<()> {
        let result = {
            let mut levels = input.lock(py, &self.levels)?;
            let kind = levels.snapshot(py, &input)?;
            pace::part_work(
                py,
                &mut *levels,
                self.channels,
                &self.engine,
                |levels, engine| {
                    let bytes = levels.convert(kind).map_err(PyValueError::new_err)?;
                    engine.with(|ports| {
                        if !ports.universes.fill(self.part, bytes) {
                            return Err(PyRuntimeError::new_err("part removed"));
                        }
                        Ok(())
                    })
                },
            )
        };
        // The caller's buffer is let go of after the locks: that can run its code.
        input.release(py);
        result
    }
}

#[pymethods]
impl DmxUsbProEnginePart {
    /// Put a frame into the next picture, as `Input::common` takes it. False for another:
    /// nothing was done.
    fn fill_common(&self, py: Python<'_>, frame: &Bound<'_, PyAny>) -> PyResult<bool> {
        let Some((input, _)) = Input::common(frame, self.channels, Some(self.each)) else {
            return Ok(false);
        };
        self.fill_input(py, input).and(Ok(true))
    }
    /// Put a frame into the next picture.
    fn fill(&self, py: Python<'_>, frame: &Bound<'_, PyAny>) -> PyResult<()> {
        self.fill_input(py, Input::new(frame)?)
    }
    fn _test_hold_lock(&self, py: Python<'_>, gate: &TestLockGate) -> PyResult<()> {
        gate.hold_lock(py, &self.levels)
    }
    /// Take the part out. The next picture has its channels dark.
    fn remove(&self, py: Python<'_>) -> PyResult<()> {
        lock(py, &self.engine)?.universes.remove(self.part);
        Ok(())
    }
}

#[pymethods]
impl DmxUsbProEngine {
    /// `dark` has the message of each port with all channels dark.
    #[new]
    fn new(dark: Vec<Vec<u8>>) -> PyResult<Self> {
        if dark.is_empty() || dark.iter().any(|m| m.len() != LEVELS + CHANNELS + 1) {
            return Err(PyValueError::new_err("invalid messages"));
        }
        Ok(Self {
            inner: Arc::new(Mutex::new(Ports {
                universes: Universes::new(LEVELS),
                dark,
            })),
        })
    }
    /// Add a part. The caller has checked that no other part has its channels.
    #[allow(clippy::too_many_arguments)]
    fn add(
        &self,
        py: Python<'_>,
        count: usize,
        port: u16,
        start_channel: usize,
        pixels_per_device: usize,
        pre_amble: Vec<u8>,
        post_amble: Vec<u8>,
        color_order: &str,
        white_mode: Option<&str>,
    ) -> PyResult<DmxUsbProEnginePart> {
        if !(1..=CHANNELS * 4).contains(&count) || !(1..=CHANNELS).contains(&start_channel) {
            return Err(PyValueError::new_err("invalid layout"));
        }
        let color = Color::new(color_order, white_mode).map_err(PyValueError::new_err)?;
        let levels = Levels::new(count, color).map_err(PyValueError::new_err)?;
        let placement = Placement::new(
            count,
            color,
            pixels_per_device,
            start_channel - 1,
            CHANNELS,
            &pre_amble,
            &post_amble,
        )
        .map_err(PyValueError::new_err)?;
        let part = lock(py, &self.inner)?
            .add(port, placement)
            .map_err(PyValueError::new_err)?;
        Ok(DmxUsbProEnginePart {
            engine: Arc::clone(&self.inner),
            part,
            levels: Mutex::new(levels),
            channels: count,
            each: color.given_channels(),
        })
    }
    /// The messages with the next picture, one for each port that shows something.
    fn encode(&self, py: Python<'_>) -> PyResult<Py<PyBytes>> {
        self.messages(py, Ports::encode)
    }
    /// The messages that turn all lights dark.
    fn blackout(&self, py: Python<'_>) -> PyResult<Py<PyBytes>> {
        self.messages(py, Ports::blackout)
    }
    fn _test_hold_lock(&self, py: Python<'_>, gate: &TestLockGate) -> PyResult<()> {
        gate.hold_lock(py, &self.inner)
    }
}
impl DmxUsbProEngine {
    fn messages(
        &self,
        py: Python<'_>,
        make: impl FnOnce(&mut Ports) -> Vec<u8> + Send,
    ) -> PyResult<Py<PyBytes>> {
        let bytes = {
            let mut ports = lock(py, &self.inner)?;
            let ports = &mut *ports;
            pace::encoding(py, ports.dark.len() * CHANNELS, || make(ports))
        };
        Ok(PyBytes::new(py, &bytes).unbind())
    }
}
