//! Registered I/O of Windows beside one send for each packet and segmentation. The results, and
//! what they were for, are in docs/speed-ideas.md. Nothing else uses this program.
//!
//!     rustc --edition 2024 -O main.rs -o registered_io.exe
//!     registered_io.exe 1500
//!
//! The argument is the number of rounds. All packets go to addresses of this computer, in
//! 127.0.0.0/8, where a thread receives them. The sender has processor 4 and that thread 8.
use std::mem::{ManuallyDrop, MaybeUninit, size_of, size_of_val, zeroed};
use std::net::{Ipv4Addr, UdpSocket};
use std::os::windows::io::{AsRawSocket, FromRawSocket};
use std::ptr::{null, null_mut};
use std::sync::atomic::{AtomicU64, Ordering::Relaxed};
use std::time::{Duration, Instant};

type Socket = usize;
type Ptr = *mut std::ffi::c_void;
/// RIO_BUF: a part of a registered buffer.
#[repr(C)]
struct Slice(Ptr, u32, u32);
type Buf = *const Slice;
/// RIORESULT: status, bytes, and the two contexts.
#[repr(C)]
#[derive(Clone, Copy)]
struct Done(i32, u32, u64, u64);
/// An IPv4 address with the size of a SOCKADDR_INET.
#[repr(C)]
struct Address {
    family: u16,
    port: u16,
    ip: [u8; 4],
    rest: [u8; 20],
}
#[repr(C)]
struct Guid(u32, u16, u16, [u8; 8]);
/// RIO_EXTENSION_FUNCTION_TABLE.
#[repr(C)]
struct Functions {
    size: u32,
    receive: [Ptr; 2],
    send: unsafe extern "system" fn(Ptr, Buf, u32, u32, Ptr) -> i32,
    send_ex: unsafe extern "system" fn(Ptr, Buf, u32, Buf, Buf, Buf, Buf, u32, Ptr) -> i32,
    close_completions: unsafe extern "system" fn(Ptr),
    create_completions: unsafe extern "system" fn(u32, Ptr) -> Ptr,
    create_requests: unsafe extern "system" fn(Socket, u32, u32, u32, u32, Ptr, Ptr, Ptr) -> Ptr,
    dequeue: unsafe extern "system" fn(Ptr, *mut Done, u32) -> u32,
    deregister: unsafe extern "system" fn(Ptr),
    notify: Ptr,
    register: unsafe extern "system" fn(*const u8, u32) -> Ptr,
    resize: [Ptr; 2],
}
#[link(name = "ws2_32")]
unsafe extern "system" {
    fn WSASocketW(f: i32, t: i32, p: i32, info: Ptr, group: u32, flags: u32) -> Socket;
    #[rustfmt::skip]
    fn WSAIoctl(
        s: Socket,
        code: u32,
        input: *const Guid,
        size: u32,
        output: Ptr,
        room: u32,
        got: *mut u32,
        overlapped: Ptr,
        routine: Ptr,
    ) -> i32;
    fn setsockopt(s: Socket, level: i32, name: i32, value: *const u8, size: i32) -> i32;
    fn bind(s: Socket, address: *const Address, size: i32) -> i32;
    fn send(s: Socket, bytes: *const u8, size: i32, flags: i32) -> i32;
    fn sendto(s: Socket, b: *const u8, n: i32, flags: i32, to: *const Address, l: i32) -> i32;
    fn WSAGetLastError() -> i32;
}
#[link(name = "kernel32")]
unsafe extern "system" {
    fn GetCurrentThread() -> Ptr;
    fn SetThreadAffinityMask(thread: Ptr, mask: usize) -> usize;
}
const MOST: usize = 59;
/// How many packets the thread has received.
static GOT: AtomicU64 = AtomicU64::new(0);
const WSA_FLAG_OVERLAPPED: u32 = 0x01;
const WSA_FLAG_REGISTERED_IO: u32 = 0x100;
const SIO_GET_MULTIPLE_EXTENSION_FUNCTION_POINTER: u32 = 0xC800_0024;
const WSAID_MULTIPLE_RIO: Guid =
    Guid(0x8509e081, 0x96dd, 0x4005, [0xb1, 0x65, 0x9e, 0x2e, 0xe8, 0xc7, 0x9e, 0x3f]);
const RIO_MSG_DEFER: u32 = 2;
/// Level and name of SO_SNDBUF, SO_RCVBUF and UDP_SEND_MSG_SIZE.
const SEND_BUFFER: (i32, i32) = (0xffff, 0x1001);
const RECEIVE_BUFFER: (i32, i32) = (0xffff, 0x1002);
const SEGMENT: (i32, i32) = (17, 2);

fn check(ok: bool, what: &str) {
    assert!(ok, "{what}: error {}", unsafe { WSAGetLastError() });
}
fn set(s: Socket, (level, name): (i32, i32), value: u32) {
    let set = unsafe { setsockopt(s, level, name, (&raw const value).cast(), 4) };
    check(set == 0, "socket option");
}
fn run_on(processor: u32) {
    unsafe { SetThreadAffinityMask(GetCurrentThread(), 1 << processor) };
}
fn address(ip: [u8; 4], port: u16) -> Address {
    Address { family: 2, port: port.to_be(), ip, rest: [0; 20] }
}
/// A bound socket, connected if it has one receiver.
fn socket(receiver: Option<u16>, flags: u32) -> Socket {
    let s = unsafe { WSASocketW(2, 2, 17, null_mut(), 0, WSA_FLAG_OVERLAPPED | flags) };
    check(s != usize::MAX, "socket");
    check(unsafe { bind(s, &address([127, 0, 0, 1], 0), 16) } == 0, "bind");
    set(s, SEND_BUFFER, 4 << 20);
    if let Some(port) = receiver {
        let socket = ManuallyDrop::new(unsafe { UdpSocket::from_raw_socket(s as u64) });
        socket.connect(("127.0.0.1", port)).unwrap();
    }
    s
}
struct Rio {
    call: Functions,
    socket: Socket,
    completions: Ptr,
    requests: Ptr,
    packets: Ptr,
    addresses: Ptr,
}
impl Rio {
    fn new(s: Socket, packets: &[u8], to: &[Address]) -> Self {
        let mut call = MaybeUninit::<Functions>::zeroed();
        let size = size_of::<Functions>() as u32;
        let id = &WSAID_MULTIPLE_RIO;
        let code = SIO_GET_MULTIPLE_EXTENSION_FUNCTION_POINTER;
        unsafe {
            let table = call.as_mut_ptr().cast();
            let got = WSAIoctl(s, code, id, 16, table, size, &mut 0, null_mut(), null_mut());
            check(got == 0, "the functions of registered I/O");
            let call = call.assume_init();
            let completions = (call.create_completions)(256, null_mut());
            check(!completions.is_null(), "completion queue");
            let requests =
                (call.create_requests)(s, 1, 1, 128, 1, completions, completions, null_mut());
            check(!requests.is_null(), "request queue");
            let packets = (call.register)(packets.as_ptr(), packets.len() as u32);
            let addresses = (call.register)(to.as_ptr().cast(), size_of_val(to) as u32);
            check(packets as isize != -1 && addresses as isize != -1, "buffer");
            Self { call, socket: s, completions, requests, packets, addresses }
        }
    }
    /// Microseconds until the calls were over, and until the last request was done.
    fn send(&self, count: usize, size: usize, each: bool, defer: bool) -> (f64, f64) {
        let start = Instant::now();
        for i in 0..count {
            let packet = Slice(self.packets, (i * size) as u32, size as u32);
            let one = size_of::<Address>();
            let to = Slice(self.addresses, (i * one) as u32, one as u32);
            let flags = if defer && i + 1 < count { RIO_MSG_DEFER } else { 0 };
            let (call, queue, no) = (&self.call, self.requests, null());
            let ok = unsafe {
                if each {
                    (call.send_ex)(queue, &packet, 1, no, &to, no, no, flags, null_mut())
                } else {
                    (call.send)(queue, &packet, 1, flags, null_mut())
                }
            };
            check(ok != 0, "request");
        }
        let called = start.elapsed();
        let (mut done, mut results) = (0, [unsafe { zeroed::<Done>() }; 64]);
        while done < count {
            let got = unsafe { (self.call.dequeue)(self.completions, results.as_mut_ptr(), 64) };
            assert!(got != u32::MAX, "corrupt queue");
            for result in &results[..got as usize] {
                assert!(result.0 == 0, "a request failed with {}", result.0);
            }
            done += got as usize;
        }
        (micros(called), micros(start.elapsed()))
    }
}
fn micros(time: Duration) -> f64 {
    time.as_secs_f64() * 1e6
}
fn median(values: &mut [f64]) -> f64 {
    values.sort_by(f64::total_cmp);
    values[values.len() / 2]
}
fn compare(rounds: usize, size: usize, count: usize, each: bool, port: u16) {
    let packets: Vec<u8> = (0..size * MOST).map(|i| i as u8).collect();
    let to: Vec<Address> = (1..=MOST as u8).map(|i| address([127, 1, 1, i], port)).collect();
    let receiver = (!each).then_some(port);
    let plain = socket(receiver, 0);
    let cut = socket(receiver, 0);
    set(cut, SEGMENT, size as u32);
    let rio = Rio::new(socket(receiver, WSA_FLAG_REGISTERED_IO), &packets, &to);
    let (bytes, all) = (size as i32, (size * count) as i32);
    let mut times: [[Vec<f64>; 2]; 4] = Default::default();
    let mut arrived = [0; 4];
    for turn in 0..rounds * 4 {
        let way = (turn + turn / 4) % 4; // Each round begins with another one.
        if way == 1 && each {
            continue; // A piece has only one address.
        }
        let (before, start) = (GOT.load(Relaxed), Instant::now());
        let (called, done) = match way {
            0 => {
                for (packet, to) in packets.chunks(size).zip(&to).take(count) {
                    let sent = unsafe {
                        if each {
                            sendto(plain, packet.as_ptr(), bytes, 0, to, 16)
                        } else {
                            send(plain, packet.as_ptr(), bytes, 0)
                        }
                    };
                    check(sent == bytes, "send");
                }
                (micros(start.elapsed()), micros(start.elapsed()))
            }
            1 => {
                check(unsafe { send(cut, packets.as_ptr(), all, 0) } == all, "one piece");
                (micros(start.elapsed()), micros(start.elapsed()))
            }
            _ => rio.send(count, size, each, way == 3),
        };
        times[way][0].push(called);
        times[way][1].push(done);
        let end = Instant::now();
        while end.elapsed() < Duration::from_micros(150) {
            std::hint::spin_loop();
        }
        arrived[way] += GOT.load(Relaxed) - before;
    }
    let receivers = if each { "an address each" } else { "one address" };
    println!("{count} packets of {size} bytes, {receivers}");
    let names = ["one send each", "segmentation", "RIO", "RIO deferred"];
    for ((name, times), arrived) in names.iter().zip(&mut times).zip(arrived) {
        let [called, done] = times;
        if !called.is_empty() {
            let (called, done) = (median(called), median(done));
            let share = arrived as f64 * 100.0 / (rounds * count) as f64;
            println!(
                "  {name:14} calls {called:6.1} us, all done {done:6.1} us, {share:5.1} % arrived"
            );
        }
    }
    unsafe {
        (rio.call.deregister)(rio.packets);
        (rio.call.deregister)(rio.addresses);
        for s in [plain, cut, rio.socket] {
            drop(UdpSocket::from_raw_socket(s as u64));
        }
        (rio.call.close_completions)(rio.completions);
    }
}
fn main() {
    let rounds = std::env::args().nth(1).map_or(1500, |n| n.parse().unwrap());
    run_on(4);
    let first = UdpSocket::bind("127.0.0.1:0").unwrap();
    let port = first.local_addr().unwrap().port();
    let others = (1..=MOST as u8).map(|i| UdpSocket::bind((Ipv4Addr::new(127, 1, 1, i), port)));
    let mut receivers: Vec<UdpSocket> = others.map(Result::unwrap).collect();
    receivers.push(first);
    for receiver in &receivers {
        set(receiver.as_raw_socket() as Socket, RECEIVE_BUFFER, 64 << 20);
        receiver.set_nonblocking(true).unwrap();
    }
    std::thread::spawn(move || {
        run_on(8);
        let mut buffer = vec![0; 65536];
        loop {
            for receiver in &receivers {
                while receiver.recv(&mut buffer).is_ok() {
                    GOT.fetch_add(1, Relaxed);
                }
            }
        }
    });
    for (size, counts) in [(638, [1, 6, 59]), (1450, [1, 6, 21])] {
        for each in [false, true] {
            for count in counts {
                compare(rounds, size, count, each, port);
            }
        }
    }
}
