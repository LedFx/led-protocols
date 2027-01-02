//! One color for a Yeelight lamp: over its UDP session, paced, or as the lines for the
//! connection of its music mode. Finding the lamp stays outside.
use crate::{
    destination::SocketDestination,
    encoders::{Channels, SendError},
    input::Input,
    output::{Output, lock},
    pace::{self, Sends},
    transport::{DatagramTransport, LetGo, Transport},
};
use pyo3::{exceptions::PyValueError, prelude::*};
use std::{
    io::{self, Write},
    sync::Mutex,
};

type Token = [u8; 32];

/// Seconds between two messages on average: lamps were seen to take 30 a second, and
/// to lose half of 40.
const MESSAGE_INTERVAL: f64 = 0.05;
/// The specification's: "once every 10s".
const KEEP_ALIVE_INTERVAL: f64 = 10.0;
/// No frame is answered, so what the lamp shows is sent again. One model ignores
/// "off" for 1.05 seconds after a color, so the next one has to come later than that.
const REFRESH_INTERVAL: f64 = 1.25;

/// The lamp's command for a color, by the name in its list of supported methods.
#[derive(Clone, Copy, Debug, PartialEq)]
pub(crate) enum Method {
    Scene,
    BackScene,
    /// A back light without scenes: its power and brightness are commands of their own.
    BackRgb,
}
impl Method {
    pub(crate) fn new(name: &str) -> Result<Self, &'static str> {
        match name {
            "set_scene" => Ok(Self::Scene),
            "bg_set_scene" => Ok(Self::BackScene),
            "bg_set_rgb" => Ok(Self::BackRgb),
            _ => Err("method must be set_scene, bg_set_scene or bg_set_rgb"),
        }
    }
    fn prefix(self) -> &'static str {
        if self == Self::Scene { "" } else { "bg_" }
    }
}

/// A color at full strength, and how bright, in percent. A lamp takes only hue and
/// saturation from the color, so a dark one would shine as brightly as any.
#[derive(Clone, Copy, Debug, PartialEq)]
struct Light {
    rgb: u32,
    brightness: u8,
}
impl Light {
    /// As dark as a lamp goes while it is on. Color 0 is not sent: some ignore it.
    const DIMMEST: Self = Self {
        rgb: 1,
        brightness: 1,
    };
    /// None for black, which no brightness shows: the least is 1.
    fn new(rgb: [u8; 3]) -> Option<Self> {
        let peak = u32::from(rgb[0].max(rgb[1]).max(rgb[2]));
        if peak == 0 {
            return None;
        }
        let rounded = |value: u32, divisor: u32| (value * 2 + divisor) / (divisor * 2);
        Some(Self {
            rgb: rgb.iter().fold(0, |all, &level| {
                all << 8 | rounded(u32::from(level) * 255, peak)
            }),
            brightness: rounded(peak * 100, 255).max(1) as u8,
        })
    }
}

/// What the lamp was last told to show.
#[derive(Clone, Copy, Debug, PartialEq)]
enum Shown {
    Unknown,
    Off,
    Lit(Light),
}

#[derive(Clone, Copy, Debug, PartialEq)]
enum Command {
    NewSession,
    KeepAlive,
    Power(bool),
    Brightness(u8),
    Rgb(u32),
    Scene(Light),
}

/// What turns the lamp from what it shows to this light.
fn light_commands(method: Method, light: Light, shown: Shown, commands: &mut Vec<Command>) {
    if method != Method::BackRgb {
        // A scene also switches the lamp on.
        commands.push(Command::Scene(light));
        return;
    }
    let old = match shown {
        Shown::Lit(old) => Some(old),
        Shown::Unknown | Shown::Off => {
            commands.push(Command::Power(true));
            None
        }
    };
    if old.map(|old| old.brightness) != Some(light.brightness) {
        commands.push(Command::Brightness(light.brightness));
    }
    if old.map(|old| old.rgb) != Some(light.rgb) {
        commands.push(Command::Rgb(light.rgb));
    }
}

/// Black is "off", as in the maker's own client. A lamp may ignore that just after a
/// color, so one that is lit is dimmed first.
fn black_commands(method: Method, shown: Shown, commands: &mut Vec<Command>) {
    if matches!(shown, Shown::Lit(_)) {
        light_commands(method, Light::DIMMEST, shown, commands);
    }
    commands.push(Command::Power(false));
}

/// Add one message with its line end. The token makes it one of a UDP session.
fn write_message(
    out: &mut Vec<u8>,
    method: Method,
    command: Command,
    id: u32,
    token: Option<&Token>,
) {
    let back = method.prefix();
    let written = match command {
        Command::NewSession => {
            write!(out, r#"{{"id":{id},"method":"udp_sess_new","params":[]"#)
        }
        Command::KeepAlive => write!(
            out,
            r#"{{"id":{id},"method":"udp_sess_keep_alive","params":["keeplive_interval","10"]"#
        ),
        Command::Power(on) => {
            let power = if on { "on" } else { "off" };
            write!(
                out,
                r#"{{"id":{id},"method":"{back}set_power","params":["{power}","sudden",0]"#
            )
        }
        Command::Brightness(brightness) => write!(
            out,
            r#"{{"id":{id},"method":"{back}set_bright","params":[{brightness},"sudden",0]"#
        ),
        Command::Rgb(rgb) => write!(
            out,
            r#"{{"id":{id},"method":"{back}set_rgb","params":[{rgb},"sudden",0]"#
        ),
        Command::Scene(Light { rgb, brightness }) => {
            // The maker's UDP client adds the duration and the effect. The
            // specification has neither, and older lamps are said to refuse them.
            let change = if token.is_some() {
                r#",0,"sudden""#
            } else {
                ""
            };
            write!(
                out,
                r#"{{"id":{id},"method":"{back}set_scene","params":["color",{rgb},{brightness}{change}]"#
            )
        }
    };
    written.expect("writing to a Vec cannot fail");
    if let Some(token) = token {
        out.extend_from_slice(br#","token":""#);
        out.extend_from_slice(token);
        out.push(b'"');
    }
    out.extend_from_slice(b"}\r\n");
}

struct State<T: DatagramTransport> {
    method: Method,
    /// None until the lamp has opened a session. It takes the token only from the
    /// socket that asked for it, so the session is opened here.
    token: Option<Token>,
    asked_for_token: bool,
    next_id: u32,
    shown: Shown,
    /// When the lamp was last told everything, also what had not changed.
    told_at: f64,
    /// Before this time no frame goes out.
    next_frame_at: f64,
    /// None until the session's first `send`.
    keep_alive_at: Option<f64>,
    unanswered: u32,
    channels: Channels,
    output: Output<T>,
}
impl<T: DatagramTransport> State<T> {
    fn new(method: Method, output: Output<T>) -> Self {
        Self {
            method,
            token: None,
            asked_for_token: false,
            next_id: 1,
            shown: Shown::Unknown,
            told_at: f64::NEG_INFINITY,
            next_frame_at: f64::NEG_INFINITY,
            keep_alive_at: None,
            unanswered: 0,
            channels: Channels::default(),
            output,
        }
    }

    /// Ask the lamp for a session. The one before is used until the answer is here.
    fn open_session(&mut self) -> Result<(), SendError> {
        self.receive()?;
        self.transmit(&[Command::NewSession])?;
        self.asked_for_token = true;
        Ok(())
    }

    /// Whether there is a session, once the answers that wait are read.
    fn receive(&mut self) -> Result<bool, SendError> {
        let mut answers = Vec::new();
        let received = self
            .output
            .transport
            .receive(&mut |answer| answers.push(answer.to_vec()));
        for answer in &answers {
            self.take_answer(answer);
        }
        received.map_err(|error| self.lost(error))?;
        Ok(self.token.is_some())
    }

    fn take_answer(&mut self, answer: &[u8]) {
        let has = |text: &[u8]| answer.windows(text.len()).any(|part| part == text);
        if has(br#""udp_sess_token""#) {
            if let Some(token) = find_token(answer)
                && self.asked_for_token
            {
                self.token = Some(token);
                self.asked_for_token = false;
                self.shown = Shown::Unknown;
                self.keep_alive_at = None;
                self.unanswered = 0;
            }
        } else if has(br#""result""#) && self.token.is_some_and(|token| has(&token)) {
            // Only the keep-alive gets such an answer.
            self.unanswered = 0;
        }
    }

    /// Send the commands as one message each.
    fn transmit(&mut self, commands: &[Command]) -> Result<(), SendError> {
        let mut messages = Vec::with_capacity(commands.len());
        for &command in commands {
            let mut message = Vec::with_capacity(160);
            let token = self
                .token
                .as_ref()
                .filter(|_| command != Command::NewSession);
            write_message(&mut message, self.method, command, self.next_id, token);
            messages.push(message);
            self.next_id = self.next_id % i32::MAX as u32 + 1;
        }
        self.output
            .send_frame(&messages)
            .map_err(|error| self.lost(error))
    }

    /// A lamp that is gone gets its first frame at once when it is back.
    fn lost(&mut self, error: io::Error) -> SendError {
        self.shown = Shown::Unknown;
        self.next_frame_at = f64::NEG_INFINITY;
        SendError::Transport(error)
    }

    /// Send the snapshot in `channels`, and the keep-alive when it is time. Returns
    /// whether the frame went out: not without a session, nor if the lamp shows it or had
    /// one just now.
    fn send(&mut self, now: f64) -> Result<bool, SendError> {
        let pixels = self.channels.convert().map_err(SendError::Frame)?;
        let light = Light::new([pixels[0], pixels[1], pixels[2]]);
        if !self.receive()? {
            return Ok(false);
        }

        let mut commands = Vec::with_capacity(4);
        let asks = now >= *self.keep_alive_at.get_or_insert(now + KEEP_ALIVE_INTERVAL);
        if asks {
            commands.push(Command::KeepAlive);
        }
        let wanted = light.map_or(Shown::Off, Shown::Lit);
        let is_stale = now - self.told_at >= REFRESH_INTERVAL;
        let shows = (wanted != self.shown || is_stale) && now >= self.next_frame_at;
        let changes_only = matches!((self.method, self.shown, wanted),
            (Method::BackRgb, Shown::Lit(_), Shown::Lit(_)) if !is_stale);
        if shows {
            match light {
                Some(light) => {
                    let shown = if changes_only {
                        self.shown
                    } else {
                        Shown::Unknown
                    };
                    light_commands(self.method, light, shown, &mut commands);
                }
                None => black_commands(self.method, self.shown, &mut commands),
            }
        }
        if commands.is_empty() {
            return Ok(false);
        }
        self.transmit(&commands)?;

        // A caller that is late once may catch up by one message, not by more.
        self.next_frame_at = self.next_frame_at.max(now - MESSAGE_INTERVAL)
            + MESSAGE_INTERVAL * commands.len() as f64;
        if asks {
            self.keep_alive_at = Some(now + KEEP_ALIVE_INTERVAL);
            self.unanswered = self.unanswered.saturating_add(1);
        }
        if shows {
            self.shown = wanted;
            if !changes_only {
                self.told_at = now;
            }
        }
        Ok(shows)
    }
}

/// The 32 hexadecimal digits after `"token":`, with or without spaces.
fn find_token(answer: &[u8]) -> Option<Token> {
    let key = br#""token""#;
    let start = answer.windows(key.len()).position(|part| part == key)?;
    let value = answer[start + key.len()..].trim_ascii_start();
    let value = value.strip_prefix(b":")?.trim_ascii_start();
    let (token, rest) = value.strip_prefix(b"\"")?.split_first_chunk()?;
    let token: &Token = token;
    (rest.starts_with(b"\"") && token.iter().all(u8::is_ascii_hexdigit)).then_some(*token)
}

impl Sends for State<Transport> {
    fn keep_gil(&mut self, let_go: Option<LetGo>) {
        self.output.transport.keep_gil(let_go);
    }
}

#[pyclass]
pub struct YeelightEngine {
    inner: Mutex<State<Transport>>,
}
impl YeelightEngine {
    fn send_input(&self, py: Python<'_>, mut input: Input, kind: u8, now: f64) -> PyResult<bool> {
        let result = {
            let mut state = input.lock(py, &self.inner)?;
            state.output.check_open()?;
            state.channels.snapshot(py, &input, kind, 3)?;
            let state = &mut *state;
            pace::work(py, state, 3, |state| state.send(now))
        };
        input.release(py);
        Ok(result?)
    }
}
#[pymethods]
impl YeelightEngine {
    #[new]
    #[pyo3(signature=(destination, method, mode="socket"))]
    fn new(destination: SocketDestination, method: &str, mode: &str) -> PyResult<Self> {
        let receiver = destination.receiver(None)?;
        let method = Method::new(method).map_err(PyValueError::new_err)?;
        let output = Output::open(receiver, mode, "batched", 4)?;
        Ok(Self {
            inner: Mutex::new(State::new(method, output)),
        })
    }
    /// Send a frame as `Input::common` takes it. None for another: nothing was done.
    fn send_common(
        &self,
        py: Python<'_>,
        frame: &Bound<'_, PyAny>,
        now: f64,
    ) -> PyResult<Option<bool>> {
        let Some((input, kind)) = Input::common(frame, 3, Some(3)) else {
            return Ok(None);
        };
        self.send_input(py, input, kind, now).map(Some)
    }
    fn send(&self, py: Python<'_>, frame: &Bound<'_, PyAny>, kind: u8, now: f64) -> PyResult<bool> {
        self.send_input(py, Input::new(frame)?, kind, now)
    }
    fn open_session(&self, py: Python<'_>) -> PyResult<()> {
        let state = &mut *lock(py, &self.inner)?;
        state.output.check_open()?;
        Ok(py.detach(|| state.open_session())?)
    }
    /// Reads the answers that wait first.
    fn has_session(&self, py: Python<'_>) -> PyResult<bool> {
        let state = &mut *lock(py, &self.inner)?;
        state.output.check_open()?;
        Ok(py.detach(|| state.receive())?)
    }
    /// What `receive` does with a datagram, for a transport that has none.
    fn _test_answer(&self, py: Python<'_>, answer: &[u8]) -> PyResult<()> {
        lock(py, &self.inner)?.take_answer(answer);
        Ok(())
    }
    #[getter]
    fn unanswered(&self, py: Python<'_>) -> PyResult<u32> {
        Ok(lock(py, &self.inner)?.unanswered)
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

/// The lines that show one pixel on a lamp in music mode, whatever it showed before.
pub(crate) fn music_lines(
    method: Method,
    rgb: [u8; 3],
    message_id: u32,
    off_for_black: bool,
) -> Vec<u8> {
    let mut commands = Vec::with_capacity(3);
    match Light::new(rgb) {
        None if off_for_black => black_commands(method, Shown::Unknown, &mut commands),
        light => light_commands(
            method,
            light.unwrap_or(Light::DIMMEST),
            Shown::Unknown,
            &mut commands,
        ),
    }
    let mut lines = Vec::with_capacity(commands.len() * 80);
    for command in commands {
        write_message(&mut lines, method, command, message_id, None);
    }
    lines
}

#[cfg(test)]
#[path = "../tests/yeelight.rs"]
mod tests;

#[cfg(fuzzing)]
#[path = "../fuzz/python/yeelight.rs"]
pub mod fuzz;
