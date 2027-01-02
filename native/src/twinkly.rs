//! Twinkly's real-time frames over UDP. HTTP login, mode and pace stay outside.
use crate::{
    buffer::NumericPolicy,
    destination::SocketDestination,
    encoders::{Channels, SendError},
    input::Input,
    output::{Output, lock},
    pace::{self, Sends},
    transport::{DatagramTransport, LetGo, Transport},
};
use pyo3::{exceptions::PyValueError, prelude::*};
use std::{ops::Range, sync::Mutex};

type Token = [u8; 8];
/// Every version has its number first, then the token.
const TOKEN: Range<usize> = 1..9;
/// Version 3 cuts a frame into fragments of this many bytes, a whole number of
/// RGB and of RGBW LEDs, and counts them in one byte.
const FRAGMENT_BYTES: usize = 900;
const MAX_FRAGMENTS: usize = 256;
const MAX_DATAGRAM: usize = 65507;

/// For each byte of an LED on the wire, the channel of its pixel.
#[derive(Clone, Copy)]
enum ChannelOrder {
    Three([usize; 3]),
    Four([usize; 4]),
}
impl ChannelOrder {
    fn new(order: &[usize]) -> Result<Self, &'static str> {
        if !(0..order.len()).all(|channel| order.contains(&channel)) {
            return Err("channel_order must name every channel once");
        }
        if let Ok(order) = order.try_into() {
            Ok(Self::Three(order))
        } else if let Ok(order) = order.try_into() {
            Ok(Self::Four(order))
        } else {
            Err("channel_order must have 3 or 4 channels")
        }
    }
    fn channels(self) -> usize {
        match self {
            Self::Three(_) => 3,
            Self::Four(_) => 4,
        }
    }
}

/// Fill the LEDs, each from its source pixel. Sources may repeat and skip pixels.
fn gather<const N: usize>(pixels: &[u8], sources: &[usize], order: [usize; N], leds: &mut [u8]) {
    let pixels = pixels.as_chunks::<N>().0;
    for (led, &source) in leds.as_chunks_mut::<N>().0.iter_mut().zip(sources) {
        let pixel = &pixels[source];
        *led = order.map(|channel| pixel[channel]);
    }
}

/// A frame's datagrams, with their headers already written.
struct Datagrams {
    packets: Vec<Vec<u8>>,
    header_bytes: usize,
    leds_per_packet: usize,
    sources: Vec<usize>,
    order: ChannelOrder,
    /// Whether the LEDs are the frame as it is.
    copied: bool,
}
impl Datagrams {
    fn new(
        version: u8,
        token: Token,
        pixel_count: usize,
        sources: Vec<usize>,
        order: ChannelOrder,
    ) -> Result<Self, &'static str> {
        if sources.is_empty() || sources.iter().any(|&source| source >= pixel_count) {
            return Err("source_pixels must name pixels of the frame");
        }
        let leds = sources.len();
        let frame_bytes = leds * order.channels();
        // What follows the token, for each datagram.
        let (tails, packet_bytes): (Vec<Vec<u8>>, usize) = match version {
            1 => {
                let count = u8::try_from(leds).map_err(|_| "version 1 takes at most 255 LEDs")?;
                (vec![vec![count]], frame_bytes)
            }
            2 => (vec![vec![0]], frame_bytes),
            3 => {
                let fragments = frame_bytes.div_ceil(FRAGMENT_BYTES);
                if fragments > MAX_FRAGMENTS {
                    return Err("version 3 takes at most 256 fragments");
                }
                let tails = (0..fragments).map(|i| vec![0, 0, i as u8]).collect();
                (tails, FRAGMENT_BYTES)
            }
            _ => return Err("version must be 1, 2 or 3"),
        };
        let header_bytes = TOKEN.end + tails[0].len();
        if version == 2 && header_bytes + frame_bytes > MAX_DATAGRAM {
            return Err("version 2 takes at most one datagram of LEDs");
        }
        let packets = tails
            .iter()
            .enumerate()
            .map(|(i, tail)| {
                let mut packet = vec![version];
                packet.extend_from_slice(&token);
                packet.extend_from_slice(tail);
                let body = packet_bytes.min(frame_bytes - i * packet_bytes);
                packet.resize(header_bytes + body, 0);
                packet
            })
            .collect();
        let in_order = match order {
            ChannelOrder::Three(order) => order == [0, 1, 2],
            ChannelOrder::Four(order) => order == [0, 1, 2, 3],
        };
        Ok(Self {
            packets,
            header_bytes,
            leds_per_packet: packet_bytes / order.channels(),
            copied: in_order && sources.iter().copied().eq(0..pixel_count),
            sources,
            order,
        })
    }
    fn set_token(&mut self, token: Token) {
        for packet in &mut self.packets {
            packet[TOKEN].copy_from_slice(&token);
        }
    }
    fn fill(&mut self, pixels: &[u8]) {
        if self.copied {
            let bodies = self.packets.iter_mut();
            let pieces = pixels.chunks(self.leds_per_packet * self.order.channels());
            for (packet, piece) in bodies.zip(pieces) {
                packet[self.header_bytes..].copy_from_slice(piece);
            }
            return;
        }
        let fragments = self.sources.chunks(self.leds_per_packet);
        for (packet, sources) in self.packets.iter_mut().zip(fragments) {
            let leds = &mut packet[self.header_bytes..];
            match self.order {
                ChannelOrder::Three(order) => gather(pixels, sources, order, leds),
                ChannelOrder::Four(order) => gather(pixels, sources, order, leds),
            }
        }
    }
}

struct State<T: DatagramTransport> {
    datagrams: Datagrams,
    channels: Channels,
    output: Output<T>,
}
impl<T: DatagramTransport> State<T> {
    /// Send the snapshot in `channels`. The packets change only once every
    /// channel is valid.
    fn send(&mut self) -> Result<(), SendError> {
        let pixels = self
            .channels
            .convert(NumericPolicy::Clip)
            .map_err(SendError::Frame)?;
        self.datagrams.fill(pixels);
        self.output
            .send_frame(&self.datagrams.packets)
            .map_err(SendError::Transport)
    }
}

impl Sends for State<Transport> {
    fn keep_gil(&mut self, let_go: Option<LetGo>) {
        self.output.transport.keep_gil(let_go);
    }
}

#[pyclass]
pub struct TwinklyEngine {
    inner: Mutex<State<Transport>>,
    /// Channels of a frame, and of an LED.
    channels: usize,
    each: usize,
}
impl TwinklyEngine {
    fn send_input(&self, py: Python<'_>, input: Input, kind: u8) -> PyResult<()> {
        let result = {
            let mut state = lock(py, &self.inner)?;
            state.output.check_open()?;
            state.channels.snapshot(py, &input, kind, self.channels)?;
            let state = &mut *state;
            pace::work(py, state, self.channels, |state| state.send())
        };
        drop(input);
        Ok(result?)
    }
}
#[pymethods]
impl TwinklyEngine {
    #[new]
    #[pyo3(signature=(destination, version, token, pixel_count, source_pixels, channel_order, mode="socket"))]
    fn new(
        destination: SocketDestination,
        version: u8,
        token: Token,
        pixel_count: usize,
        source_pixels: Vec<usize>,
        channel_order: Vec<usize>,
        mode: &str,
    ) -> PyResult<Self> {
        let receiver = destination.receiver(None)?;
        let datagrams = ChannelOrder::new(&channel_order)
            .and_then(|order| Datagrams::new(version, token, pixel_count, source_pixels, order))
            .map_err(PyValueError::new_err)?;
        let output = Output::open(receiver, mode, "batched", datagrams.packets.len())?;
        let each = datagrams.order.channels();
        Ok(Self {
            channels: pixel_count * each,
            each,
            inner: Mutex::new(State {
                datagrams,
                channels: Channels::default(),
                output,
            }),
        })
    }
    /// Send a frame as `Input::common` takes it. False for another: nothing was done.
    fn send_common(&self, py: Python<'_>, frame: &Bound<'_, PyAny>) -> PyResult<bool> {
        let Some((input, kind)) = Input::common(frame, self.channels, Some(self.each)) else {
            return Ok(false);
        };
        self.send_input(py, input, kind).and(Ok(true))
    }
    fn send(&self, py: Python<'_>, frame: &Bound<'_, PyAny>, kind: u8) -> PyResult<()> {
        self.send_input(py, Input::new(frame)?, kind)
    }
    fn set_token(&self, py: Python<'_>, token: Token) -> PyResult<()> {
        let mut state = lock(py, &self.inner)?;
        state.output.check_open()?;
        state.datagrams.set_token(token);
        Ok(())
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
    fn captures(&self, py: Python<'_>) -> PyResult<Vec<(Vec<u8>, String)>> {
        Ok(lock(py, &self.inner)?.output.transport.captures())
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
#[path = "../tests/twinkly.rs"]
mod tests;
