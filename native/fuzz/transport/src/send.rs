//! Batches of datagrams over real sockets of 127.0.0.1, against a simple model: the system
//! was given the first datagrams of the batch, as many as the transport says, each once,
//! whole and in order, and what it took arrives so.
use crate::input::Input;
use crate::transport::{Datagram, DatagramTransport, Deadline, Destinations, Transport};
use libc::plan::{Report, SEES_EVERY_SEND, Sent, Step, system};
use std::cell::RefCell;
use std::io::{self, ErrorKind};
use std::net::{Ipv4Addr, SocketAddr, SocketAddrV4, UdpSocket};
use std::time::{Duration, Instant};

const GROUP: Ipv4Addr = Ipv4Addr::new(239, 255, 0, 1);
/// Steps of a program, and datagrams of a batch. More would only be slower.
const STEPS: usize = 12;
const MOST: usize = 200;
/// What the datagrams of a batch may take up together, with what the kernel adds to each:
/// a receiver's buffer has room for it. Linux rounds the memory of each up to a power of
/// two. Under Miri the buffer has the size that Linux gives, here and there only 64 KiB.
const ROOM: usize = if cfg!(miri) { 45_000 } else { 300_000 };
const OVERHEAD: usize = 1280;
/// The transport reads answers into a buffer of this size.
const LARGEST_ANSWER: usize = 2048;

/// Linux's numbers: EINTR, EAGAIN, ENOBUFS, ECONNREFUSED, EHOSTUNREACH, ENETUNREACH, EIO,
/// EINVAL, EMSGSIZE, EPERM and ENOMEM.
const FAILURES: [i32; 11] = [4, 11, 105, 111, 113, 101, 5, 22, 90, 1, 12];

thread_local! {
    /// The open sockets of the last program, as a new one takes a while: three, and the
    /// one in the group.
    static KEPT: RefCell<Vec<(SocketAddrV4, UdpSocket)>> = const { RefCell::new(Vec::new()) };
}

struct World {
    transport: Transport,
    /// The one that the transport is connected to, if it is.
    receiver: Option<SocketAddrV4>,
    /// Where datagrams go, and the socket there. None is a closed port.
    places: Vec<(SocketAddrV4, Option<UdpSocket>)>,
    /// The transport's own address on its connected socket, once something came from it.
    sender: Option<SocketAddr>,
    /// What the receiver answered and the transport hasn't read, and whether it may have
    /// dropped some.
    answers: Vec<Vec<u8>>,
    dropped: bool,
    /// Whether anything happened yet that can make a send fail.
    troubled: bool,
    closed: bool,
}

/// True if the transport was connected to itself.
pub fn run(data: &[u8]) -> bool {
    let _one = crate::one_at_a_time();
    let mut input = Input(data);
    let mut world = World::new(&mut input);
    for _ in 0..STEPS {
        if input.is_empty() {
            break;
        }
        match input.below(12) {
            0..=6 => world.send(&mut input),
            7 => world.answer(&mut input),
            8 | 9 => world.receive(&mut input),
            // Miri of January 2027 crashes when a datagram meets a closed port.
            10 if !cfg!(miri) => world.open_or_close_a_port(&mut input),
            _ if input.below(4) == 0 => {
                world.transport.close();
                world.closed = true;
            }
            _ => world.keep_gil(&mut input),
        }
    }
    system().itself
}

fn listen(address: SocketAddrV4) -> io::Result<UdpSocket> {
    let socket = loop {
        match UdpSocket::bind(address) {
            // Under WSL2 libFuzzer's timer can interrupt it.
            Err(error) if error.kind() == ErrorKind::Interrupted => {}
            result => break result?,
        }
    };
    socket.set_nonblocking(true)?;
    if !cfg!(miri) {
        socket2::SockRef::from(&socket).set_recv_buffer_size(1024 * 1024)?;
    }
    Ok(socket)
}

fn address(socket: &UdpSocket) -> SocketAddrV4 {
    match socket.local_addr().unwrap() {
        SocketAddr::V4(address) => address,
        SocketAddr::V6(_) => unreachable!(),
    }
}

/// Another thread stands for Python's others: the sender's state has to go along.
fn elsewhere(work: &mut (dyn FnMut() + Send)) {
    std::thread::scope(|scope| {
        scope.spawn(work);
    });
}

/// Takes what is left in a socket. False if that has no end.
fn emptied(socket: &UdpSocket) -> bool {
    (0..1000).any(|_| {
        let result = socket.recv(&mut [0; 1]);
        result.is_err_and(|error| error.kind() == ErrorKind::WouldBlock)
    })
}

impl Drop for World {
    fn drop(&mut self) {
        let places = self.places.drain(..);
        KEPT.set(
            places
                .filter_map(|(at, socket)| Some((at, socket?)))
                .collect(),
        );
    }
}

impl World {
    fn new(input: &mut Input) -> Self {
        let mut kept = KEPT.take();
        kept.retain(|(_, socket)| emptied(socket));
        let (in_group, alone): (Vec<_>, Vec<_>) = kept
            .into_iter()
            .partition(|(address, _)| *address.ip() == GROUP);
        let opened = std::iter::repeat_with(|| {
            let socket = listen(SocketAddrV4::new(Ipv4Addr::LOCALHOST, 0)).unwrap();
            (address(&socket), socket)
        });
        let places = alone.into_iter().chain(opened).take(3);
        let mut places: Vec<_> = places.map(|(at, socket)| (at, Some(socket))).collect();
        let kind = input.below(3);
        // Windows and macOS would deliver to a group by other rules, and Miri has none.
        let group = cfg!(all(target_os = "linux", not(miri))) && kind != 1;
        if group {
            let (at, socket) = in_group.into_iter().next().unwrap_or_else(|| {
                let socket = listen(SocketAddrV4::new(GROUP, 0)).unwrap();
                socket
                    .join_multicast_v4(&GROUP, &Ipv4Addr::LOCALHOST)
                    .unwrap();
                (address(&socket), socket)
            });
            places.push((at, Some(socket)));
        }
        let receiver = (kind != 0).then_some(places[0].0);
        let destinations = match (kind, receiver) {
            (1, Some(receiver)) => Destinations::Receiver(receiver),
            (_, Some(receiver)) => Destinations::ReceiverAndGroups(receiver),
            (_, None) => Destinations::Groups,
        };
        system().old = input.below(8) == 7;
        let backend = input.pick(&["segmented", "batched", "portable"]);
        let size = input.pick(&[64, 1, 2, 3, 4, 16, 63, 65, 130, 1024]);
        let broadcast = input.yes() && !cfg!(miri);
        let transport = Transport::open(destinations, broadcast, "socket", backend, size);
        let transport = transport.unwrap();
        if group {
            transport.socket().unwrap().loopback_multicast().unwrap();
        }
        Self {
            transport,
            receiver,
            places,
            sender: None,
            answers: Vec::new(),
            dropped: false,
            troubled: false,
            closed: false,
        }
    }

    fn keep_gil(&mut self, input: &mut Input) {
        let same_thread: fn(&mut (dyn FnMut() + Send)) = |work| work();
        let ways = [None, Some(same_thread), Some(elsewhere as _)];
        self.transport.keep_gil(input.pick(&ways));
    }

    fn open_or_close_a_port(&mut self, input: &mut Input) {
        let choice = input.byte();
        let index = usize::from(choice % 2);
        let (address, socket) = &mut self.places[index];
        if socket.take().is_none() {
            // Another program may have taken the port meanwhile, or the transport itself.
            *socket = listen(*address).ok();
        } else if index == 0 && choice & 0x60 == 0x20 && !self.transport.connected() {
            // By chance Linux does it once in 28,000 times.
            system().own = Some(*address);
        }
        self.troubled = true;
        if index == 0 {
            self.dropped = true;
        }
    }

    /// What the system does with the next calls.
    fn plan(&mut self, input: &mut Input) {
        for _ in 0..input.below(6) {
            let step = match input.byte() {
                0..=95 => Step::Pass,
                96..=159 => Step::Accept(input.below(66)),
                number => Step::Fail(FAILURES[usize::from(number) % FAILURES.len()]),
            };
            self.troubled |= matches!(step, Step::Fail(_) | Step::Accept(0));
            if let Step::Fail(_) = step {
                self.dropped = true;
                for _ in 0..input.below(3) {
                    // Most are ICMP's "destination unreachable", with some code.
                    system().reports.push_back(Report {
                        origin: input.pick(&[2, 2, 2, 1, 3, 4]),
                        kind: input.pick(&[3, 3, 3, 11, 12]),
                        code: input.pick(&[3, 1, 0, 4, 13]),
                        number: input.pick(&[111, 113, 101, 90, 0]),
                        second: input.yes(),
                        error: input.below(8) != 7,
                        interrupted: input.below(8) == 7,
                    });
                }
            }
            system().sends.push_back(step);
        }
        for _ in 0..input.below(3) {
            let step = input.pick(&[
                Step::Pass,
                Step::Fail(FAILURES[0]),
                Step::Accept(1),
                Step::Accept(0),
            ]);
            system().waits.push_back(step);
        }
    }

    fn send(&mut self, input: &mut Input) {
        let sizes = sizes(input);
        let seed = input.byte();
        // Each has an allocation of its own, which ends where the datagram ends.
        let payloads: Vec<Box<[u8]>> = (0..)
            .zip(&sizes)
            .map(|(n, &s)| content(seed, n, s))
            .collect();
        let (way, first) = (input.below(4), input.below(self.places.len()));
        let mut bits = 0;
        let packets: Vec<Datagram<'_>> = (0..)
            .zip(&payloads)
            .map(|(number, bytes)| {
                let place = match way {
                    0 | 1 => first,
                    // Runs of eight to the same.
                    2 => number / 8 % self.places.len(),
                    _ => {
                        if number % 4 == 0 {
                            bits = input.byte();
                        }
                        usize::from(bits >> (number % 4 * 2) & 3) % self.places.len()
                    }
                };
                let destination = self.places[place].0;
                Datagram { bytes, destination }
            })
            .collect();
        self.plan(input);
        let wait = input.pick(&[5000, 5000, 20, 0]);
        let fits =
            |packet: &Datagram<'_>| packet.bytes.len() <= 65_507 && self.has_socket_for(packet);
        let all = !self.troubled && !self.closed && wait == 5000 && packets.iter().all(fits);
        // No sender makes one so large. Answers that wait are dropped for it, and then the
        // next batch fails too.
        if sizes.iter().any(|&size| size > 65_507) {
            (self.troubled, self.dropped) = (true, true);
        }
        let deadline = Instant::now() + Duration::from_millis(wait);

        system().sent = Some(Vec::new());
        let transport = &mut self.transport;
        let mut result = Ok(0);
        let mut work = || result = transport.send_batch(&packets, &mut Deadline::at(deadline));
        if input.below(8) == 7 {
            elsewhere(&mut work);
        } else {
            work();
        }
        let sent = system().sent.take().unwrap();
        let refused = system().refused;
        // What was left over is not for the next batch.
        system().forget_plans();

        if all {
            let count = packets.len();
            assert!(
                matches!(result, Ok(sent) if sent == count),
                "{result:?} of {count}"
            );
        }
        if SEES_EVERY_SEND {
            self.check(&packets, &result, &sent, refused);
            if system().itself {
                let own = sent.iter().filter(|sent| sent.to.is_none() && !sent.lost);
                self.answers.extend(own.map(|sent| sent.bytes.clone()));
                // Its buffer may have no room for all of them.
                self.dropped = true;
            }
            let arrives = |place| {
                let here = move |(sent, packet): &(&Sent, &Datagram)| {
                    !sent.lost && packet.destination == place
                };
                let both = sent.iter().zip(&packets);
                both.filter(here)
                    .map(|(sent, _)| sent.bytes.clone())
                    .collect()
            };
            self.drain(arrives, true);
        } else {
            let whole = result.is_ok();
            let count = result.unwrap_or(packets.len());
            let arrives = |place| {
                let here = |packet: &&Datagram| packet.destination == place;
                let sent = packets[..count].iter().filter(here);
                sent.map(|packet| packet.bytes.to_vec()).collect()
            };
            self.drain(arrives, whole);
        }
    }

    /// A transport for one receiver alone sends to nobody else.
    fn has_socket_for(&self, packet: &Datagram<'_>) -> bool {
        let alone = self.places.len() == 3 && self.receiver.is_some();
        !alone || Some(packet.destination) == self.receiver
    }

    /// The system was given what the transport says.
    fn check(
        &self,
        packets: &[Datagram<'_>],
        result: &io::Result<usize>,
        sent: &[Sent],
        refused: Option<i32>,
    ) {
        match result {
            Ok(count) => {
                assert_eq!(sent.len(), *count, "another count than was sent");
                // Time that is over ends nothing by itself.
                if let Some(next) = packets.get(*count) {
                    let refused = refused.is_some() || !self.has_socket_for(next);
                    assert!(refused, "gave up without a refusal");
                }
            }
            Err(error) if error.kind() == ErrorKind::TimedOut => {
                // EINTR or EAGAIN. On the connected socket any error may be about an earlier
                // datagram, and then the next one is tried again.
                let again = match refused {
                    Some(4 | 11) => true,
                    Some(number) => number > 0 && Some(packets[0].destination) == self.receiver,
                    None => false,
                };
                assert!(again, "{refused:?} is no lack of time");
                assert!(sent.is_empty());
            }
            Err(error) if self.closed => {
                assert_eq!(error.kind(), ErrorKind::NotConnected);
                assert!(sent.is_empty());
            }
            // It must reach the caller, also after some went out.
            Err(error)
                if matches!(
                    error.kind(),
                    ErrorKind::ConnectionRefused
                        | ErrorKind::HostUnreachable
                        | ErrorKind::NetworkUnreachable
                ) =>
            {
                assert!(sent.len() <= packets.len());
            }
            Err(error) => assert!(sent.is_empty(), "{error} after {} datagrams", sent.len()),
        }
        for (number, (sent, packet)) in sent.iter().zip(packets).enumerate() {
            assert!(
                sent.bytes == packet.bytes,
                "datagram {number} has other bytes"
            );
            // The connected socket is for the receiver, and only for it.
            let to = (self.receiver != Some(packet.destination)).then_some(packet.destination);
            assert_eq!(sent.to, to, "datagram {number} goes elsewhere");
        }
    }

    /// What is at each place, is what was sent there: all of it, or the first of it.
    fn drain(&mut self, arrives: impl Fn(SocketAddrV4) -> Vec<Vec<u8>>, all: bool) {
        let mut buffer = vec![0; 65_536];
        for (index, (address, socket)) in self.places.iter().enumerate() {
            let Some(socket) = socket else { continue };
            let expected = arrives(*address);
            let mut count = 0;
            loop {
                // Elsewhere than on Linux a datagram may need a moment.
                let waits = !SEES_EVERY_SEND && count < expected.len();
                let patience = if waits { 200 } else { 0 };
                match receive_within(socket, &mut buffer, Duration::from_millis(patience)) {
                    Ok((size, from)) => {
                        assert!(count < expected.len(), "a datagram more than was sent");
                        assert!(buffer[..size] == expected[count], "another datagram");
                        count += 1;
                        if index == 0 && self.receiver.is_some() {
                            self.sender = Some(from);
                        }
                    }
                    Err(error) if error.kind() == ErrorKind::WouldBlock => break,
                    // Windows says that an answer met a closed port.
                    Err(_) => {}
                }
            }
            assert!(!all || count == expected.len(), "a datagram is missing");
        }
    }

    /// The receiver sends to the transport.
    fn answer(&mut self, input: &mut Input) {
        if let (Some(sender), (_, Some(receiver))) = (self.sender, &self.places[0]) {
            for number in 0..input.below(4) {
                let size = input.number() % 3000;
                let answer = content(0x80, number, size);
                // The transport's buffer is as large as Linux gives, here and there 64 KiB.
                let sizes = self.answers.iter().map(Vec::len).chain([size]);
                if sizes.map(|size| 2 * size + OVERHEAD).sum::<usize>() > 45_000 {
                    break;
                }
                if receiver.send_to(&answer, sender).is_ok() {
                    self.answers.push(answer.into_vec());
                }
            }
        }
    }

    fn receive(&mut self, input: &mut Input) {
        if input.below(4) == 3 {
            self.plan(input);
        }
        let mut read: Vec<Vec<u8>> = Vec::new();
        let result = self
            .transport
            .receive(&mut |datagram| read.push(datagram.to_vec()));
        system().forget_plans();
        let mut answers = std::mem::take(&mut self.answers);
        // Windows gives no part of a datagram that is too large.
        answers.retain(|answer| !cfg!(windows) || answer.len() <= LARGEST_ANSWER);
        for answer in &mut answers {
            answer.truncate(LARGEST_ANSWER);
        }
        // All, or what is left after it dropped some: in order, and nothing else.
        let mut left = answers.iter();
        for answer in &read {
            assert!(
                left.any(|known| known == answer),
                "an answer that nobody gave"
            );
        }
        // A report of the last batch comes before any is read, and of its own datagrams there
        // may be more than it reads at once.
        if result.is_err() || system().itself {
            self.answers = left.cloned().collect();
        }
        if result.is_ok() && !self.dropped && !self.closed && SEES_EVERY_SEND {
            assert_eq!(read.len(), answers.len(), "an answer is missing");
        }
        self.dropped = self.places[0].1.is_none() || result.is_err();
    }
}

fn receive_within(
    socket: &UdpSocket,
    buffer: &mut [u8],
    patience: Duration,
) -> io::Result<(usize, SocketAddr)> {
    let end = Instant::now() + patience;
    loop {
        match socket.recv_from(buffer) {
            Err(error) if error.kind() == ErrorKind::WouldBlock && Instant::now() < end => {
                std::thread::sleep(Duration::from_millis(1));
            }
            result => return result,
        }
    }
}

/// Bytes that no other datagram of the batch has, as far as its size allows.
fn content(seed: u8, number: usize, size: usize) -> Box<[u8]> {
    let mut bytes: Box<[u8]> = (0..size)
        .map(|index| {
            (index as u8)
                .wrapping_mul(7)
                .wrapping_add(seed ^ number as u8)
        })
        .collect();
    for (byte, tag) in bytes.iter_mut().zip([number as u8, seed]) {
        *byte = tag;
    }
    bytes
}

fn sizes(input: &mut Input) -> Vec<usize> {
    // Around what one packet, and one send with segmentation, can carry.
    const EDGES: [usize; 12] = [
        638, 0, 1, 2, 1471, 1472, 1473, 1450, 9000, 32_754, 65_507, 65_508,
    ];
    let size = |input: &mut Input| match input.byte() {
        choice if choice < 128 => EDGES[usize::from(choice) % EDGES.len()],
        _ => input.number() % 1500,
    };
    let count = match input.byte() {
        count if count < 160 => usize::from(count) % 12,
        count => usize::from(count) % MOST,
    };
    let first = size(input);
    let way = input.below(5);
    let mut sizes: Vec<usize> = (0..count)
        .map(|number| match way {
            0 | 1 => first,
            2 => size(input),
            // Runs of one size with a shorter one at the end of each.
            3 if number % 8 == 7 => first / 2,
            3 => first,
            _ => first.saturating_sub(number),
        })
        .collect();
    if way == 1
        && let Some(last) = sizes.last_mut()
    {
        *last = size(input);
    }
    let mut room = 0;
    let fits = sizes.iter().take_while(|&&size| {
        room += 2 * size + OVERHEAD;
        room <= ROOM
    });
    let count = fits.count();
    sizes.truncate(count);
    sizes
}
