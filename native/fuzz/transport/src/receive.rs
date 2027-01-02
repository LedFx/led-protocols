//! Datagrams to the recorder's socket. It must give each as it was sent, with who sent it
//! and a time between before and after.
use crate::input::Input;
use crate::socket::Receiver;
use libc::plan::{Step, system};
use std::cell::RefCell;
use std::io::ErrorKind;
use std::net::{Ipv4Addr, SocketAddr, SocketAddrV4, UdpSocket};
use std::time::{Duration, SystemTime, UNIX_EPOCH};

struct World {
    /// Each with its way: one by one, and in batches.
    receivers: [Receiver; 2],
    senders: [UdpSocket; 2],
}

thread_local! {
    /// Kept, since the buffers of a batch are 4 MB.
    static WORLD: RefCell<World> = RefCell::new(World {
        receivers: [false, true].map(|batched| Receiver::new(0, batched).unwrap()),
        senders: [0; 2].map(|port| UdpSocket::bind((Ipv4Addr::LOCALHOST, port)).unwrap()),
    });
}

fn now() -> u64 {
    SystemTime::now()
        .duration_since(UNIX_EPOCH)
        .unwrap()
        .as_nanos() as u64
}

pub fn run(data: &[u8]) {
    let _one = crate::one_at_a_time();
    WORLD.with_borrow_mut(|world| world.run(&mut Input(data)));
}

impl World {
    fn run(&mut self, input: &mut Input) {
        let receiver = &mut self.receivers[1 - input.below(2)];
        let to = SocketAddrV4::new(Ipv4Addr::LOCALHOST, receiver.port().unwrap());
        for _ in 0..8 {
            if input.is_empty() {
                break;
            }
            let before = now();
            let mut sent = Vec::new();
            let mut room = if cfg!(miri) { 45_000 } else { 300_000usize };
            for number in 0..input.below(100) {
                let size = match input.byte() {
                    0 => 65_507,
                    1..8 => 0,
                    8..16 => input.number(),
                    small => usize::from(small) * 6,
                };
                let size = size.min(65_507);
                // As Linux counts it: the memory of each rounded up to a power of two.
                let needed = 2 * size + 1280;
                if room < needed {
                    break;
                }
                room -= needed;
                let bytes: Vec<u8> = (0..size).map(|index| (index * 7 + number) as u8).collect();
                let sender = &self.senders[number % 2];
                assert_eq!(sender.send_to(&bytes, to).unwrap(), size);
                sent.push((bytes, sender.local_addr().unwrap()));
            }
            system().reads.clear();
            for _ in 0..input.below(4) {
                let step = match input.byte() {
                    byte if byte < 128 => Step::Accept(usize::from(byte) % 65),
                    byte if byte < 160 => Step::Fail(4),
                    _ => Step::Pass,
                };
                system().reads.push_back(step);
            }

            system().doubled = input.yes();
            let mut count = 0;
            let (mut interrupted, mut waited) = (0, 0);
            loop {
                let result = receiver.receive(|bytes, from, time| {
                    let (expected, sender) = &sent[count];
                    let sizes = (count, bytes.len(), expected.len());
                    assert!(bytes == expected.as_slice(), "another datagram: {sizes:?}");
                    assert_eq!(SocketAddr::V4(from), *sender);
                    // The two clocks are the same, but the kernel's may be read coarsely.
                    let moment = 50_000_000;
                    assert!(
                        (before - moment..=now() + moment).contains(&time),
                        "another time"
                    );
                    count += 1;
                });
                match result {
                    Ok(()) => {}
                    Err(error) if error.kind() == ErrorKind::Interrupted => {
                        interrupted += 1;
                        assert!(interrupted < 5);
                    }
                    Err(error) => {
                        assert_eq!(error.kind(), ErrorKind::WouldBlock);
                        if count == sent.len() || waited == 200 {
                            break;
                        }
                        waited += 1;
                        std::thread::sleep(Duration::from_millis(1));
                    }
                }
            }
            assert_eq!(count, sent.len(), "a datagram is missing");
        }
    }
}
