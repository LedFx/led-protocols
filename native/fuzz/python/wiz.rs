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

/// Each step: what the lamp answers before a call, the color to send or None for `service`,
/// and milliseconds since the last one.
pub fn run(key: Option<[u8; 16]>, steps: &[(Vec<Vec<u8>>, Option<[u8; 3]>, u16)]) {
    let mut state = State {
        layout: Layout::new(None, FIRST_CUSTOM_SCENE, 10, false).unwrap(),
        key: key.map(|key| hmac::Key::new(hmac::HMAC_SHA256, &key)),
        pace: Pace {
            interval: Duration::from_millis(50),
            sent_and_due: None,
        },
        sent: Vec::new(),
        next: Vec::new(),
        waiting: false,
        request: Vec::new(),
        refusal: None,
        channels: Channels::default(),
        output: Output::new(Light::default(), "127.0.0.1:38899".parse().unwrap()),
        clock: Clock::new(None),
    };
    let start = Instant::now();
    let (mut now, mut expected, mut has_frame) = (0, None, false);
    let mut unread: Vec<Vec<u8>> = Vec::new();
    for (answers, color, pause) in steps {
        now += u64::from(*pause);
        let time = start + Duration::from_millis(now);
        state
            .output
            .transport
            .answers
            .extend(answers.iter().cloned());
        unread.extend(answers.iter().cloned());
        let before = state.output.transport.got.len();
        let sent = if let Some(color) = color {
            has_frame = true;
            state.channels.test_bytes(color.to_vec());
            state.send(time, now).unwrap()
        } else {
            state.service(time, now).unwrap()
        };
        assert_eq!(state.output.transport.got.len() - before, usize::from(sent));
        // Before the first frame nobody reads them.
        if !has_frame {
            assert!(!sent, "there is nothing to send");
            continue;
        }
        if let Some(answer) = unread.drain(..).next_back() {
            expected = code(&answer);
        }
        assert_eq!(state.refusal, expected);
    }
    state.close(true, now);
    for request in &state.output.transport.got {
        assert!(request.starts_with(b"{") && request.ends_with(b"}"));
    }
    let last = String::from_utf8(state.output.transport.got.pop().unwrap()).unwrap();
    assert!(last.contains("\"state\":false"));
}
