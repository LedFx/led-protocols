use super::*;
use crate::transport::MemoryTransport;
use std::collections::VecDeque;
use std::time::Instant;

/// Takes as many datagrams as each step says, and then all.
#[derive(Default)]
struct Steps {
    steps: VecDeque<io::Result<usize>>,
    batches: Vec<usize>,
    deadlines: Vec<Instant>,
}
impl DatagramTransport for Steps {
    fn send_batch(
        &mut self,
        packets: &[Datagram<'_>],
        deadline: &mut Deadline,
    ) -> io::Result<usize> {
        self.batches.push(packets.len());
        self.deadlines.push(deadline.end(Instant::now));
        self.steps.pop_front().unwrap_or(Ok(packets.len()))
    }
    fn close(&mut self) {}
}
fn output(steps: impl IntoIterator<Item = io::Result<usize>>) -> Output<Steps> {
    let transport = Steps {
        steps: steps.into_iter().collect(),
        ..Steps::default()
    };
    Output::new(transport, "127.0.0.1:4048".parse().unwrap())
}

#[test]
fn a_frame_of_any_size_goes_out_whole_and_in_order() {
    for count in [0, 1, 15, 16, 17, 128, 129, 1023, 1024, 1025, 2049] {
        let packets: Vec<[u8; 2]> = (0..count).map(|i: u16| i.to_be_bytes()).collect();
        let transport = MemoryTransport {
            capture: true,
            packets: Vec::new(),
        };
        let mut output = Output::new(transport, "127.0.0.1:4048".parse().unwrap());
        output.send_frame(&packets).unwrap();
        let sent: Vec<&[u8]> = output
            .transport
            .packets
            .iter()
            .map(|(packet, _)| packet.as_slice())
            .collect();
        assert_eq!(sent, packets);
        let count = u64::from(count);
        assert_eq!(output.counters.all(), (count, 2 * count, 0));
    }
}

#[test]
fn what_went_out_of_a_frame_is_counted_and_the_frame_fails() {
    let packets = vec![[0; 3]; 1500];
    let refused = || Err(io::ErrorKind::ConnectionRefused.into());
    for (steps, kind, counters, batches) in [
        (vec![Ok(5)], io::ErrorKind::TimedOut, (5, 15, 1), 1),
        (
            vec![Ok(1024), Ok(6)],
            io::ErrorKind::TimedOut,
            (1030, 3090, 1),
            2,
        ),
        (
            vec![refused()],
            io::ErrorKind::ConnectionRefused,
            (0, 0, 1),
            1,
        ),
        (
            vec![Ok(1024), refused()],
            io::ErrorKind::ConnectionRefused,
            (1024, 3072, 1),
            2,
        ),
    ] {
        let mut output = output(steps);
        assert_eq!(output.send_frame(&packets).unwrap_err().kind(), kind);
        assert_eq!(output.counters.all(), counters);
        assert_eq!(output.transport.batches.len(), batches);
        // One budget for all of it.
        let deadlines = &output.transport.deadlines;
        assert!(deadlines.iter().all(|deadline| *deadline == deadlines[0]));
    }
}

#[test]
fn a_frame_allocates_nothing() {
    for count in [1, 16, 17, 129, 1500] {
        let packets = vec![vec![0; 100]; count];
        let transport = MemoryTransport {
            capture: false,
            packets: Vec::new(),
        };
        let mut output = Output::new(transport, "127.0.0.1:4048".parse().unwrap());
        let before = crate::buffer::test_allocation_count();
        output.send_frame(&packets).unwrap();
        assert_eq!(crate::buffer::test_allocation_count(), before);
    }
}

#[test]
#[ignore = "manual measurement of what a send costs before the OS; no CI timing threshold"]
fn benchmark_send_frame() {
    use std::hint::black_box;
    for count in [1, 4, 16, 17, 105, 256, 1042] {
        let packets = vec![vec![0; 1450]; count];
        let transport = MemoryTransport {
            capture: false,
            packets: Vec::new(),
        };
        let mut output = Output::new(transport, "127.0.0.1:4048".parse().unwrap());
        for trial in 0..5 {
            let loops = 20_000;
            let begin = Instant::now();
            for _ in 0..loops {
                output.send_frame(black_box(&packets)).unwrap();
            }
            println!(
                "send-frame packets={count} trial={trial} ns={}",
                begin.elapsed().as_nanos() / loops
            );
        }
    }
}
