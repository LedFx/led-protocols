//! A LIFX light that answers anything, against a model of the frames in flight.
use super::*;
use crate::fuzz::Light;

/// Each step: what the light answers before a frame, the frame, and milliseconds since the
/// last one.
pub fn run(source: u32, steps: &[(Vec<Vec<u8>>, [u8; 6], u16)]) {
    let sources = vec![Some(1), None, Some(0)];
    let packets = Packets::new([7; 6], source, Shape::Strip, 2, sources).unwrap();
    let mut state = State {
        packets,
        in_flight: InFlight {
            source: source.to_le_bytes(),
            frames: Vec::new(),
        },
        next_sequence: 0,
        channels: Channels::default(),
        output: Output::new(Light::default(), "127.0.0.1:56700".parse().unwrap()),
    };
    let start = Instant::now();
    let (mut now, mut sequence) = (0_u64, 0_u8);
    // The model: the number of each frame that waits, and when it went out.
    let mut waiting: Vec<(u8, u64)> = Vec::new();
    for (answers, frame, pause) in steps {
        now += u64::from(*pause);
        state.output.transport.answers = answers.iter().cloned().collect();
        state.channels.test_bytes(frame.to_vec());
        let sent = state.send(start + Duration::from_millis(now)).unwrap();

        for answer in answers {
            let field = |at: usize, n: usize| answer.get(at..at + n);
            if field(0, 36).is_some()
                && field(32, 2) == Some(&[45, 0])
                && field(4, 4) == Some(&source.to_le_bytes())
            {
                waiting.retain(|(number, _)| Some(&[*number][..]) != field(23, 1));
            }
        }
        waiting.retain(|(_, at)| now - at <= 1000);
        assert_eq!(sent, waiting.len() < 2, "paced as the acknowledgements say");
        if sent {
            waiting.retain(|(number, _)| *number != sequence);
            waiting.push((sequence, now));
            sequence = sequence.wrapping_add(1);
        }
    }
    for packet in &state.output.transport.got {
        assert_eq!(packet.len(), 36 + 8 + 82 * 8);
    }
}
