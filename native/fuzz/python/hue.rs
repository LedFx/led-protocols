//! A Hue bridge on a bad network: real handshakes with a DTLS server made of the same crate,
//! whose datagrams get lost, come twice, late, cut and changed, among others that it never
//! sent.
use super::config::HueConfig;
use super::session::Session;
use bytes::BytesMut;
use rtc_dtls::{
    cipher_suite::CipherSuiteId,
    config::{ConfigBuilder, HandshakeConfig},
    endpoint::{Endpoint, EndpointEvent},
};
use rtc_shared::TransportProtocol;
use std::{
    net::SocketAddr,
    sync::{Arc, LazyLock},
    time::{Duration, Instant},
};

#[derive(arbitrary::Arbitrary, Debug)]
pub enum Step {
    /// Everything that waits goes to the other side, as on a good network.
    Deliver,
    /// One of the datagrams for us that waits, or that came before, goes to us again.
    Repeat(u8),
    /// The same with some bytes changed, and cut or made longer.
    Change {
        which: u8,
        changes: Vec<(u16, u8)>,
        length: i8,
    },
    /// Everything for us is lost.
    Lose,
    /// Just bytes.
    Bytes(Vec<u8>),
    /// A record with a valid header around anything.
    Record {
        kind: u8,
        epoch: u8,
        number: u8,
        body: Vec<u8>,
    },
    /// A fragment of a handshake message.
    Fragment {
        kind: u8,
        message: u8,
        length: u16,
        offset: u16,
        body: Vec<u8>,
    },
    Wait(u16),
    Frame(Vec<u8>),
    /// The bridge sends us something, or ends the session.
    FromBridge(Vec<u8>),
    BridgeCloses,
}

fn record(kind: u8, epoch: u8, number: u8, body: &[u8]) -> Vec<u8> {
    // Change cipher spec, alert, handshake, application data, or none of them.
    let mut bytes = vec![
        20 + kind % 5,
        0xfe,
        0xfd,
        0,
        epoch % 3,
        0,
        0,
        0,
        0,
        0,
        number,
    ];
    bytes.extend_from_slice(&(body.len() as u16).to_be_bytes());
    bytes.extend_from_slice(body);
    bytes
}

/// Made once, as it takes 2 ms.
static BRIDGE: LazyLock<Arc<HandshakeConfig>> = LazyLock::new(|| {
    let config = ConfigBuilder::default()
        .with_crypto_provider(Arc::new(rtc_crypto::providers::RingProvider::new()))
        .with_cipher_suites(vec![CipherSuiteId::Tls_Psk_With_Aes_128_Gcm_Sha256])
        .with_psk(Some(Arc::new(|_| Ok(vec![42; 16]))))
        .build(false, None);
    Arc::new(config.unwrap())
});

pub fn run(steps: &[Step]) {
    let local: SocketAddr = "127.0.0.1:3100".parse().unwrap();
    let second = Duration::from_secs(1);
    let config = HueConfig::new(
        "127.0.0.1:2100".parse().unwrap(),
        b"id".to_vec(),
        vec![42; 16],
        second,
        second,
        second,
    )
    .unwrap();
    let server = Some(Arc::clone(&BRIDGE));
    let mut bridge = Endpoint::new(config.peer, TransportProtocol::UDP, server);
    let mut client = Session::new(&config, local).unwrap();
    let mut now = Instant::now();
    client.start(now).unwrap();

    let mut bridge_ready = false;
    // What the bridge sent, and how much of it reached us.
    let mut sent: Vec<Vec<u8>> = Vec::new();
    let mut delivered = 0;
    for step in steps {
        let pick = |which: &u8| sent.get(usize::from(*which) % sent.len().max(1)).cloned();
        let for_us = match step {
            Step::Deliver => {
                while let Some(packet) = client.poll_transmit() {
                    for event in bridge
                        .read(now, local, None, BytesMut::from(&packet[..]))
                        .unwrap_or_default()
                    {
                        bridge_ready |= matches!(event, EndpointEvent::HandshakeComplete);
                    }
                }
                while let Some(packet) = bridge.poll_transmit() {
                    sent.push(packet.message.to_vec());
                }
                let new = sent[delivered..].to_vec();
                delivered = sent.len();
                new
            }
            Step::Repeat(which) => pick(which).into_iter().collect(),
            Step::Change {
                which,
                changes,
                length,
            } => pick(which)
                .map(|mut bytes| {
                    let length = bytes.len().saturating_add_signed(isize::from(*length));
                    bytes.resize(length, 0);
                    for (at, change) in changes {
                        if let Some(byte) = bytes.get_mut(usize::from(*at)) {
                            *byte ^= change;
                        }
                    }
                    bytes
                })
                .into_iter()
                .collect(),
            Step::Lose => {
                while let Some(packet) = bridge.poll_transmit() {
                    sent.push(packet.message.to_vec());
                }
                delivered = sent.len();
                Vec::new()
            }
            Step::Bytes(bytes) => vec![bytes.clone()],
            Step::Record {
                kind,
                epoch,
                number,
                body,
            } => vec![record(*kind, *epoch, *number, body)],
            Step::Fragment {
                kind,
                message,
                length,
                offset,
                body,
            } => {
                let [_, a, b, c] = u32::from(*length).to_be_bytes();
                let [_, d, e, f] = u32::from(*offset).to_be_bytes();
                let [_, g, h, i] = (body.len() as u32).to_be_bytes();
                let mut bytes = vec![*kind, a, b, c, 0, *message, d, e, f, g, h, i];
                bytes.extend_from_slice(body);
                vec![record(2, 0, *message, &bytes)]
            }
            Step::Wait(milliseconds) => {
                now += Duration::from_millis(u64::from(*milliseconds));
                if client.next_timeout().is_some_and(|at| now >= at) && client.timeout(now).is_err()
                {
                    return;
                }
                let _ = bridge.handle_timeout(local, now);
                Vec::new()
            }
            Step::Frame(frame) => {
                assert!(
                    client.write(now, frame).is_ok() || !client.connected() || frame.len() > 8192
                );
                Vec::new()
            }
            Step::FromBridge(bytes) => {
                let _ = bridge.write(now, local, bytes);
                Vec::new()
            }
            Step::BridgeCloses => {
                let _ = bridge.close(now);
                Vec::new()
            }
        };
        for datagram in for_us {
            // The engine ends its session after any error.
            if client.read(now, datagram).is_err() {
                return;
            }
            assert!(
                !client.connected() || bridge_ready,
                "connected to somebody who doesn't know the key"
            );
        }
    }
}
