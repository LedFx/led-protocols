use super::*;
use crate::transport::{Datagram, Deadline};

const TOKEN: Token = *b"1420cc0cfd377cf441181585db77611c";

/// Accepts every message, and has the answers a test puts into it.
#[derive(Default)]
struct Lamp {
    answers: Vec<Vec<u8>>,
    sent: Vec<String>,
    is_gone: bool,
}
impl DatagramTransport for Lamp {
    fn send_batch(&mut self, packets: &[Datagram<'_>], _: &mut Deadline) -> io::Result<usize> {
        if self.is_gone {
            return Err(io::ErrorKind::ConnectionRefused.into());
        }
        let text = |p: &Datagram<'_>| String::from_utf8(p.bytes.to_vec()).unwrap();
        self.sent.extend(packets.iter().map(text));
        Ok(packets.len())
    }
    fn receive(&mut self, each: &mut dyn FnMut(&[u8])) -> io::Result<()> {
        if self.is_gone {
            return Err(io::ErrorKind::ConnectionRefused.into());
        }
        self.answers.drain(..).for_each(|answer| each(&answer));
        Ok(())
    }
    fn close(&mut self) {}
}

fn token_answer(token: &str) -> Vec<u8> {
    format!(r#"{{"id":1,"method":"udp_sess_token","params":{{"token":"{token}"}}}}"#).into_bytes()
}

fn state(method: Method) -> State<Lamp> {
    let destination = "127.0.0.1:55444".parse().unwrap();
    let mut state = State::new(method, Output::new(Lamp::default(), destination));
    assert!(!state.connect(0.0).unwrap());
    state.take_answer(&token_answer(std::str::from_utf8(&TOKEN).unwrap()));
    assert!(state.connect(0.0).unwrap());
    state.output.transport.sent.clear();
    state
}

fn show(state: &mut State<Lamp>, rgb: [u8; 3], now: f64) -> bool {
    state.channels.test_bytes(rgb.to_vec());
    state.send(now).unwrap()
}

#[test]
fn a_dark_color_is_the_full_one_with_less_brightness() {
    let light = |rgb| Light::new(rgb).map(|light| (light.rgb, light.brightness));
    assert_eq!(light([0, 0, 0]), None);
    assert_eq!(light([255, 128, 0]), Some((0xff8000, 100)));
    assert_eq!(light([128, 64, 0]), Some((0xff8000, 50)));
    assert_eq!(light([0, 0, 1]), Some((0x0000ff, 1)));
    assert_eq!(light([3, 3, 3]), Some((0xffffff, 1)));
    assert_eq!(light([4, 4, 4]), Some((0xffffff, 2)));
}

#[test]
fn a_token_is_32_digits_and_taken_once_when_asked_for() {
    let mut state = state(Method::Scene);
    let other = "0123456789abcdefABCDEF0123456789";
    state.take_answer(&token_answer(other));
    assert_eq!(state.token, Some(TOKEN));
    state.is_gone = true;
    assert!(!state.connect(1.0).unwrap());
    for wrong in [
        "",
        &other[1..],
        &format!("{other}0"),
        &other.replace('a', "\\"),
    ] {
        state.take_answer(&token_answer(wrong));
        assert_eq!(state.token, Some(TOKEN));
    }
    let whole = token_answer(other);
    for size in 0..whole.len() - 3 {
        state.take_answer(&whole[..size]);
        assert_eq!(state.token, Some(TOKEN));
    }
    state.take_answer(&whole);
    assert_eq!(state.token.unwrap(), other.as_bytes());
    // As the specification prints it.
    assert_eq!(
        find_token(b"{\"params\": {\n\"token\" : \"1420cc0cfd377cf441181585db77611c\"}}"),
        Some(TOKEN)
    );
}

#[test]
fn only_an_answer_of_this_session_shows_that_it_lives() {
    let mut state = state(Method::Scene);
    for tick in 0..=40 {
        show(&mut state, [1, 2, 3], f64::from(tick));
    }
    assert_eq!(state.unanswered, 4);
    let answer = |token: &str| format!(r#"{{"id":4,"result":["ok"],"token":"{token}"}}"#);
    let token = std::str::from_utf8(&TOKEN).unwrap();
    for wrong in [
        answer("00000000000000000000000000000000"),
        format!(r#"{{"id":4,"error":{{"code":-1}},"token":"{token}"}}"#),
        answer(&token[1..]),
        String::new(),
    ] {
        state.output.transport.answers.push(wrong.into_bytes());
        show(&mut state, [1, 2, 3], 41.0);
        assert_eq!(state.unanswered, 4);
    }
    state
        .output
        .transport
        .answers
        .push(answer(token).into_bytes());
    show(&mut state, [1, 2, 3], 41.0);
    assert_eq!(state.unanswered, 0);
}

#[test]
fn a_lamp_that_is_back_gets_its_first_frame_at_once_and_whole() {
    let mut state = state(Method::BackRgb);
    assert!(show(&mut state, [9, 9, 9], 0.0));
    state.output.transport.is_gone = true;
    state.channels.test_bytes(vec![9, 9, 8]);
    // So soon that it would be too early for a lamp that was there all the time.
    assert!(state.send(0.01).is_err());
    assert!(state.send(0.01).is_err());
    state.output.transport.is_gone = false;
    state.output.transport.sent.clear();
    assert!(state.send(0.01).unwrap());
    let has = |name: &str| state.output.transport.sent.iter().any(|m| m.contains(name));
    assert!(has("bg_set_power") && has("bg_set_bright") && has("bg_set_rgb"));
    assert_eq!(state.output.transport.sent.len(), 3);
}

#[test]
fn the_ids_start_again_before_they_leave_the_range_of_an_int() {
    let mut state = state(Method::Scene);
    state.next_id = i32::MAX as u32;
    assert!(show(&mut state, [100, 0, 0], 0.0));
    assert!(show(&mut state, [200, 0, 0], 1.0));
    assert!(state.output.transport.sent[0].starts_with(r#"{"id":2147483647,"#));
    assert!(state.output.transport.sent[1].starts_with(r#"{"id":1,"#));
}
