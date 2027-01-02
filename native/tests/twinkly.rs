use super::*;
use crate::transport::{Datagram, Deadline};
use std::{
    hint::black_box,
    io,
    time::{Duration, Instant},
};

const RGB: Profile = Profile::Rgb;
const RGBW: Profile = Profile::Rgbw;
const TOKEN_A: Token = [1, 2, 3, 4, 5, 6, 7, 8];

/// A strip: each LED shows the pixel of its own number.
fn strip(version: u8, leds: usize, profile: Profile) -> Result<Datagrams, &'static str> {
    Datagrams::new(version, TOKEN_A, leds, (0..leds).collect(), profile)
}

#[test]
fn each_version_has_its_limit() {
    assert!(strip(1, 255, RGB).is_ok());
    assert!(strip(1, 256, RGB).is_err());
    // 10 header bytes, then whole LEDs up to 65507 bytes.
    assert_eq!(strip(2, 21832, RGB).unwrap().packets[0].len(), 65506);
    assert!(strip(2, 21833, RGB).is_err());
    assert_eq!(strip(3, 76800, RGB).unwrap().packets.len(), 256);
    assert!(strip(3, 76801, RGB).is_err());
    assert_eq!(strip(3, 57600, RGBW).unwrap().packets.len(), 256);
    assert!(strip(3, 57601, RGBW).is_err());
}

/// Accepts the first datagrams of a frame only, as a full socket buffer does.
struct AcceptsOne;
impl DatagramTransport for AcceptsOne {
    fn send_batch(&mut self, _: &[Datagram<'_>], deadline: &mut Deadline) -> io::Result<usize> {
        let left = deadline
            .end(Instant::now)
            .saturating_duration_since(Instant::now());
        assert!(left <= Duration::from_millis(200) && left > Duration::ZERO);
        Ok(1)
    }
    fn close(&mut self) {}
}

#[test]
fn a_frame_that_goes_out_in_part_is_an_error() {
    let mut state = State {
        datagrams: strip(3, 301, RGB).unwrap(),
        channels: Channels::default(),
        output: Output::new(AcceptsOne, "127.0.0.1:7777".parse().unwrap()),
        clock: Clock::new(None),
        unsent: false,
        last: None,
    };
    state.channels.test_bytes(vec![0; 903]);
    assert!(matches!(
        state.send(),
        Err(SendError::Transport(e)) if e.kind() == io::ErrorKind::TimedOut
    ));
}

#[test]
#[ignore = "manual packing measurement; no CI timing threshold"]
fn benchmark_fill() {
    for (leds, profile) in [(250, RGB), (250, RGBW), (1200, RGB), (1200, RGBW)] {
        let pixels = 1024;
        let frame: Vec<u8> = (0..pixels * profile.channels()).map(|i| i as u8).collect();
        let scattered = (0..leds).map(|led| led * 389 % pixels).collect();
        let mut datagrams = Datagrams::new(3, TOKEN_A, pixels, scattered, profile).unwrap();
        for trial in 0..5 {
            let loops = 20_000;
            let begin = Instant::now();
            for _ in 0..loops {
                datagrams.fill(black_box(&frame));
                black_box(&datagrams.packets);
            }
            println!(
                "twinkly-fill leds={leds} channels={} trial={trial} ns={}",
                profile.channels(),
                begin.elapsed().as_nanos() / loops
            );
        }
    }
}
