//! A Yeelight lamp that answers anything, against a plain search for its token.
use super::*;
use crate::fuzz::Light as Lamp;

/// The 32 digits after the first `"token"`, a colon and a quote, one byte at a time.
fn token(answer: &[u8]) -> Option<Vec<u8>> {
    let key = b"\"token\"";
    let mut at = (0..answer.len()).find(|&i| answer[i..].starts_with(key))? + key.len();
    for mark in [b':', b'"'] {
        while answer.get(at)?.is_ascii_whitespace() {
            at += 1;
        }
        if answer[at] != mark {
            return None;
        }
        at += 1;
    }
    let digits: Vec<u8> = (at..at + 32)
        .map_while(|i| answer.get(i).copied())
        .collect();
    (digits.len() == 32
        && digits
            .iter()
            .all(|c| matches!(c, b'0'..=b'9' | b'a'..=b'f' | b'A'..=b'F'))
        && answer.get(at + 32) == Some(&b'"'))
    .then_some(digits)
}

fn contains(answer: &[u8], text: &[u8]) -> bool {
    (0..answer.len()).any(|i| answer[i..].starts_with(text))
}

/// Each step: what the lamp answers before a frame, the color, whether the session is opened
/// again first, and milliseconds since the last one.
pub fn run(method: u8, steps: &[(Vec<Vec<u8>>, [u8; 3], bool, u16)]) {
    let method = [Method::Scene, Method::BackScene, Method::BackRgb][usize::from(method % 3)];
    let output = Output::new(Lamp::default(), "127.0.0.1:55444".parse().unwrap());
    let mut state = State::new(method, output);
    let (mut expected, mut asked, mut now) = (None, false, 0.0);
    for (answers, color, open, pause) in steps {
        now += f64::from(*pause) / 1000.0;
        if *open {
            state.open_session().unwrap();
            asked = true;
        }
        state.output.transport.answers = answers.iter().cloned().collect();
        state.channels.test_bytes(color.to_vec());
        let before = state.output.transport.got.len();
        let shown = state.send(now).unwrap();
        for answer in answers {
            if asked
                && contains(answer, b"\"udp_sess_token\"")
                && let Some(token) = token(answer)
            {
                expected = Some(token);
                asked = false;
            }
        }
        assert_eq!(state.token.map(|t| t.to_vec()), expected);
        let sent = &state.output.transport.got[before..];
        assert!(!shown || !sent.is_empty());
        for message in sent {
            let token = expected
                .as_ref()
                .expect("nothing goes out without a session");
            assert!(contains(message, token) && message.ends_with(b"}\r\n"));
        }
    }
}
