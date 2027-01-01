//! Records the datagrams that reach a port of 127.0.0.1, with their times of arrival.
//! It knows no protocol. Production senders never import it.
mod recording;
mod socket;
use recording::{LOOPBACK, Recording};
use std::{
    error::Error,
    fs::File,
    io::{self, BufWriter, Read, Write},
    net::SocketAddrV4,
    sync::{
        Arc,
        atomic::{AtomicBool, Ordering},
    },
    time::{Duration, Instant},
};

const USAGE: &str = "usage: ledfx-receiver PORT|0 portable|batched [FILE.pcapng]";
/// It stops when nothing came for so long after the sender was done, or after DRAIN.
const QUIET: Duration = Duration::from_millis(20);
const DRAIN: Duration = Duration::from_millis(200);

fn main() -> Result<(), Box<dyn Error>> {
    let arguments: Vec<String> = std::env::args().skip(1).collect();
    let (port, batched, file) = match arguments.as_slice() {
        [port, way] => (port, way, None),
        [port, way, file] => (port, way, Some(file)),
        _ => return Err(USAGE.into()),
    };
    let batched = match batched.as_str() {
        "portable" => false,
        "batched" => true,
        _ => return Err(USAGE.into()),
    };
    let mut receiver = socket::Receiver::new(port.parse()?, batched)?;
    // Made before anything arrives, so that a file that can't be written is no surprise.
    let file = file.map(File::create).transpose()?;

    let stopped = Arc::new(AtomicBool::new(false));
    let stop = Arc::clone(&stopped);
    std::thread::spawn(move || {
        // Any byte stops it, and so does the end of the program that started it.
        let _ = io::stdin().read(&mut [0]);
        stop.store(true, Ordering::Release);
    });
    let to = SocketAddrV4::new(LOOPBACK, receiver.port()?);
    println!(
        "{{\"port\":{},\"receive_buffer_bytes\":{},\"backend\":\"{}\",\"clock\":\"{}\"}}",
        to.port(),
        receiver.buffer_size()?,
        receiver.backend,
        receiver.clock,
    );
    io::stdout().flush()?;

    let mut recording = Recording::default();
    let (mut packets, mut bytes) = (0u64, 0u64);
    let mut stopping = None;
    let mut last = Instant::now();
    loop {
        let now = Instant::now();
        if stopping.is_none() && stopped.load(Ordering::Acquire) {
            stopping = Some(now);
        }
        if stopping
            .is_some_and(|since: Instant| now - since.max(last) >= QUIET || now - since >= DRAIN)
        {
            break;
        }
        let received = receiver.receive(|content, from, nanoseconds| {
            packets += 1;
            bytes += content.len() as u64;
            if file.is_some() {
                recording.add(content, from, nanoseconds);
            }
        });
        match received {
            Ok(()) => last = now,
            // It doesn't sleep, so that no sender pays for waking it up.
            Err(error) if error.kind() == io::ErrorKind::WouldBlock => std::hint::spin_loop(),
            Err(error) if error.kind() == io::ErrorKind::Interrupted => {}
            Err(error) => return Err(error.into()),
        }
    }

    let dropped = receiver.kernel_drops();
    if let Some(file) = file {
        let mut file = BufWriter::new(file);
        recording.write(&mut file, to, receiver.clock, dropped)?;
        file.flush()?;
    }
    let dropped = dropped.map_or("null".to_owned(), |count| count.to_string());
    println!("{{\"packets\":{packets},\"bytes\":{bytes},\"kernel_drops\":{dropped}}}");
    Ok(())
}
