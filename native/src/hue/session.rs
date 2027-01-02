use super::config::{HueConfig, HueError};
use bytes::BytesMut;
use rtc_dtls::cipher_suite::CipherSuiteId;
use rtc_dtls::config::{ConfigBuilder, HandshakeConfig};
use rtc_dtls::endpoint::{Endpoint, EndpointEvent};
use rtc_shared::TransportProtocol;
use std::net::SocketAddr;
use std::sync::Arc;
use std::time::Instant;

pub const CLOSE_NOTIFY: u8 = 0;

/// The header and the body of the first record, and what follows it. Nothing if it is cut off.
fn first_record(datagram: &[u8]) -> Option<(&[u8; 13], &[u8], &[u8])> {
    // The type, the version, the epoch, the number and the length.
    let (header, rest) = datagram.split_first_chunk()?;
    let length = usize::from(u16::from_be_bytes([header[11], header[12]]));
    let (body, next) = rest.split_at_checked(length)?;
    Some((header, body, next))
}

/// A datagram without the end that is no whole record. rtc-dtls 0.21.4 gives an error for all
/// of it, and then anybody could end a session with one byte. RFC 6347, 4.1.2.7: drop what
/// isn't valid and keep the session.
fn whole_records(datagram: &[u8]) -> &[u8] {
    let mut rest = datagram;
    while let Some((_, [_, ..], next)) = first_record(rest) {
        rest = next;
    }
    &datagram[..datagram.len() - rest.len()]
}

/// The code of the alert in a datagram, if it isn't encrypted. Those that refuse a session
/// are not, as there are no keys yet.
pub fn alert_in_clear(mut datagram: &[u8]) -> Option<u8> {
    const ALERT: u8 = 21;
    while let Some((header, body, next)) = first_record(datagram) {
        if let ([ALERT, _, _, 0, 0, ..], [_level, code]) = (header, body) {
            return Some(*code);
        }
        datagram = next;
    }
    None
}

pub struct Session {
    endpoint: Endpoint,
    handshake: Arc<HandshakeConfig>,
    peer: SocketAddr,
    connected: bool,
}

impl Session {
    pub fn new(config: &HueConfig, local: SocketAddr) -> Result<Self, HueError> {
        let provider = Arc::new(rtc_crypto::providers::RingProvider::new());
        let key = config.key.clone();
        let handshake = ConfigBuilder::default()
            .with_crypto_provider(provider)
            .with_cipher_suites(vec![CipherSuiteId::Tls_Psk_With_Aes_128_Gcm_Sha256])
            // rtc-dtls overwrites neither this copy nor the secret that it makes of it.
            .with_psk(Some(Arc::new(move |_| Ok(key.as_ref().to_vec()))))
            .with_psk_identity_hint(Some(config.identity.clone()))
            .build(true, Some(config.peer))
            .map_err(|_| HueError::Configuration("invalid DTLS configuration"))?;
        Ok(Self {
            endpoint: Endpoint::new(local, TransportProtocol::UDP, None),
            handshake: Arc::new(handshake),
            peer: config.peer,
            connected: false,
        })
    }

    pub fn start(&mut self, now: Instant) -> Result<(), HueError> {
        self.endpoint
            .connect(now, self.peer, self.handshake.clone(), None)
            .map_err(|_| HueError::Protocol("DTLS operation failed"))
    }

    pub fn read(&mut self, now: Instant, bytes: Vec<u8>) -> Result<(), HueError> {
        let records = whole_records(&bytes);
        if records.is_empty() {
            return Ok(());
        }
        let events = self
            .endpoint
            .read(now, self.peer, None, BytesMut::from(records))
            // rtc-dtls doesn't say which alert it was.
            .map_err(|_| match alert_in_clear(records) {
                Some(alert) if !self.connected => HueError::Alert(alert),
                _ => HueError::Protocol("DTLS operation failed"),
            })?;
        // Hue has no receive API: drop established application data after the
        // adapter's bounded drain. Only the authenticated engine event connects.
        for event in events {
            match event {
                EndpointEvent::HandshakeComplete => self.connected = true,
                // rtc-dtls 0.21.2 and later report the bridge's close_notify as an
                // event instead of a read error. Fail the read as before, so the
                // adapter disposes the session and the caller sees it end.
                EndpointEvent::PeerClosed => {
                    self.connected = false;
                    return Err(HueError::Alert(CLOSE_NOTIFY));
                }
                _ => {}
            }
        }
        Ok(())
    }

    pub fn write(&mut self, now: Instant, bytes: &[u8]) -> Result<(), HueError> {
        if !self.connected {
            return Err(HueError::Lost);
        }
        self.endpoint
            .write(now, self.peer, bytes)
            .map_err(|_| HueError::Protocol("DTLS operation failed"))
    }

    pub fn connected(&self) -> bool {
        self.connected
    }

    pub fn next_timeout(&self) -> Option<Instant> {
        self.endpoint.poll_timeout(&self.peer)
    }

    pub fn timeout(&mut self, now: Instant) -> Result<(), HueError> {
        self.endpoint
            .handle_timeout(self.peer, now)
            .map_err(|_| HueError::Protocol("DTLS operation failed"))
    }

    pub fn poll_transmit(&mut self) -> Option<Vec<u8>> {
        self.endpoint
            .poll_transmit()
            .map(|message| message.message.to_vec())
    }

    pub fn close(&mut self, now: Instant) -> Result<(), HueError> {
        self.connected = false;
        self.endpoint
            .close(now)
            .map_err(|_| HueError::Protocol("DTLS operation failed"))
    }
}
