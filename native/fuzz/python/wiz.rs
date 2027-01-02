//! A WiZ lamp that answers anything, against a plain search for its error.
use super::*;
use crate::fuzz::Light;

/// The number after the first `"code":` that follows the first `"error"`.
fn code(answer: &[u8]) -> Option<i32> {
    let text = String::from_utf8(answer.to_vec()).ok()?;
    let error = text.find("\"error\"")? + 7;
    let code = error + text[error..].find("\"code\":")? + 7;
    let mut digits = String::new();
    for letter in text[code..].trim_start().chars() {
        if !(letter == '-' || letter.is_ascii_digit()) {
            break;
        }
        digits.push(letter);
    }
    digits.parse().ok()
}

/// Each step: what the lamp answers before a frame, the color, and milliseconds since the
/// last one.
pub fn run(key: Option<[u8; 16]>, steps: &[(Vec<Vec<u8>>, [u8; 3], u16)]) {
    let mut state = State {
        layout: Layout::new(None, FIRST_CUSTOM_SCENE, 10, false).unwrap(),
        key: key.map(|key| hmac::Key::new(hmac::HMAC_SHA256, &key)),
        pace: Pace {
            interval: Duration::from_millis(50),
            sent_and_due: None,
        },
        sent: Vec::new(),
        next: Vec::new(),
        request: Vec::new(),
        refusal: None,
        channels: Channels::default(),
        output: Output::new(Light::default(), "127.0.0.1:38899".parse().unwrap()),
    };
    let start = Instant::now();
    let (mut now, mut expected) = (0, None);
    for (answers, color, pause) in steps {
        now += u64::from(*pause);
        state.output.transport.answers = answers.iter().cloned().collect();
        state.channels.test_bytes(color.to_vec());
        state.send(start + Duration::from_millis(now), now).unwrap();
        if let Some(answer) = answers.last() {
            expected = code(answer);
        }
        assert_eq!(state.refusal, expected);
    }
    for request in &state.output.transport.got {
        assert!(request.starts_with(b"{") && request.ends_with(b"}"));
    }
}
