//! Datagrams with their times of arrival, and the file that holds them.
//!
//! The file is pcapng (draft-ietf-opsawg-pcapng), which Wireshark and tcpdump read. A
//! socket gives the content of a datagram only, so each gets a header of IPv4 and UDP
//! with the addresses it had.
use std::{
    io::{self, Write},
    net::{Ipv4Addr, SocketAddrV4},
};

const RAW_IP: u16 = 101;
const HEADERS: usize = 28;

struct Datagram {
    nanoseconds: u64,
    from: SocketAddrV4,
    end: usize,
}

#[derive(Default)]
pub struct Recording {
    datagrams: Vec<Datagram>,
    content: Vec<u8>,
}

impl Recording {
    pub fn add(&mut self, content: &[u8], from: SocketAddrV4, nanoseconds: u64) {
        self.content.extend_from_slice(content);
        self.datagrams.push(Datagram {
            nanoseconds,
            from,
            end: self.content.len(),
        });
    }

    /// Write the file. `clock` says whose time of arrival it has, and `dropped` is how
    /// many more datagrams came than the system had room for.
    pub fn write(
        &self,
        out: &mut impl Write,
        to: SocketAddrV4,
        clock: &str,
        dropped: Option<u64>,
    ) -> io::Result<()> {
        // The byte order, version 1.0, and a section of unknown length.
        let mut section = Vec::new();
        section.extend_from_slice(&0x1A2B_3C4Du32.to_le_bytes());
        section.extend_from_slice(&[1, 0, 0, 0]);
        section.extend_from_slice(&u64::MAX.to_le_bytes());
        block(out, 0x0A0D_0D0A, &section)?;

        let mut interface = Vec::new();
        interface.extend_from_slice(&RAW_IP.to_le_bytes());
        interface.extend_from_slice(&[0; 6]);
        option(
            &mut interface,
            3,
            format!("time of arrival: {clock}").as_bytes(),
        );
        option(&mut interface, 9, &[9]); // nanoseconds
        option(&mut interface, 0, &[]);
        block(out, 1, &interface)?;

        let mut start = 0;
        for datagram in &self.datagrams {
            let content = &self.content[start..datagram.end];
            start = datagram.end;
            let size = (HEADERS + content.len()) as u32;
            let mut packet = Vec::with_capacity(20 + HEADERS + content.len());
            packet.extend_from_slice(&0u32.to_le_bytes());
            time(&mut packet, datagram.nanoseconds);
            packet.extend_from_slice(&size.to_le_bytes());
            packet.extend_from_slice(&size.to_le_bytes());
            headers(&mut packet, datagram.from, to, content.len());
            packet.extend_from_slice(content);
            block(out, 6, &packet)?;
        }

        if let Some(dropped) = dropped {
            let mut statistics = 0u32.to_le_bytes().to_vec();
            time(
                &mut statistics,
                self.datagrams.last().map_or(0, |last| last.nanoseconds),
            );
            option(&mut statistics, 5, &dropped.to_le_bytes());
            option(&mut statistics, 0, &[]);
            block(out, 5, &statistics)?;
        }
        Ok(())
    }
}

fn block(out: &mut impl Write, kind: u32, body: &[u8]) -> io::Result<()> {
    let padding = body.len().next_multiple_of(4) - body.len();
    let size = ((12 + body.len() + padding) as u32).to_le_bytes();
    out.write_all(&kind.to_le_bytes())?;
    out.write_all(&size)?;
    out.write_all(body)?;
    out.write_all(&[0; 3][..padding])?;
    out.write_all(&size)
}

fn option(body: &mut Vec<u8>, code: u16, value: &[u8]) {
    body.extend_from_slice(&code.to_le_bytes());
    body.extend_from_slice(&(value.len() as u16).to_le_bytes());
    body.extend_from_slice(value);
    body.resize(body.len().next_multiple_of(4), 0);
}

fn time(body: &mut Vec<u8>, nanoseconds: u64) {
    body.extend_from_slice(&((nanoseconds >> 32) as u32).to_le_bytes());
    body.extend_from_slice(&(nanoseconds as u32).to_le_bytes());
}

fn headers(packet: &mut Vec<u8>, from: SocketAddrV4, to: SocketAddrV4, content: usize) {
    let start = packet.len();
    packet.extend_from_slice(&[0x45, 0]);
    packet.extend_from_slice(&((HEADERS + content) as u16).to_be_bytes());
    packet.extend_from_slice(&[0, 0, 0, 0, 64, 17, 0, 0]);
    packet.extend_from_slice(&from.ip().octets());
    packet.extend_from_slice(&to.ip().octets());
    let sum: u32 = packet[start..]
        .as_chunks::<2>()
        .0
        .iter()
        .map(|pair| u32::from(u16::from_be_bytes(*pair)))
        .sum();
    let sum = (sum & 0xffff) + (sum >> 16);
    let sum = (sum & 0xffff) + (sum >> 16);
    packet[start + 10..start + 12].copy_from_slice(&(!(sum as u16)).to_be_bytes());
    packet.extend_from_slice(&from.port().to_be_bytes());
    packet.extend_from_slice(&to.port().to_be_bytes());
    packet.extend_from_slice(&((8 + content) as u16).to_be_bytes());
    packet.extend_from_slice(&[0, 0]); // UDP over IPv4 may leave out its checksum
}

pub const LOOPBACK: Ipv4Addr = Ipv4Addr::LOCALHOST;
