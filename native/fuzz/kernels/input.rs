//! Frames made of the bytes that a fuzzer changes.
use super::place::Place;

/// Reads the data from the front. After its end come zeros, and plain levels.
pub struct Input<'a>(pub &'a [u8]);

impl Input<'_> {
    fn next(&mut self) -> Option<u8> {
        let (&first, rest) = self.0.split_first()?;
        self.0 = rest;
        Some(first)
    }
    pub fn byte(&mut self) -> u8 {
        self.next().unwrap_or(0)
    }
    fn array<const N: usize>(&mut self) -> [u8; N] {
        std::array::from_fn(|_| self.byte())
    }
    /// Mostly up to three blocks of the widest kernel and a few more, sometimes thousands.
    pub fn length(&mut self) -> usize {
        let [first, second] = self.array();
        match first {
            0..255 => usize::from(first) % 160,
            // Rare, as one such frame takes as long as many short ones.
            255 => usize::from(second) * 16 + usize::from(second) % 16,
        }
    }
    /// Both ends of the pages, and one place with other bytes around it. All are the same to
    /// Miri.
    pub fn places(&mut self) -> Vec<Place> {
        let other = Place::At(usize::from(self.byte()));
        if cfg!(miri) {
            vec![other]
        } else {
            vec![Place::Front, Place::Back, other]
        }
    }
    pub fn bytes(&mut self, count: usize) -> Vec<u8> {
        (0..count)
            .map(|i| self.next().unwrap_or((i * 79) as u8))
            .collect()
    }
    /// Levels near the limits of every rule, plain ones, and any bits at all.
    pub fn levels<L: Level>(&mut self, count: usize) -> Vec<L> {
        (0..count)
            .map(|i| match self.next() {
                None => L::from_f64((i * 7919 % 256) as f64 + 0.25),
                Some(tag @ 0..96) => L::from_f64(EDGES[usize::from(tag) % EDGES.len()]),
                Some(96..176) => {
                    L::from_f64(f64::from(u16::from_le_bytes(self.array())) / 64.0 - 300.0)
                }
                Some(_) => L::from_bits(u64::from_le_bytes(self.array())),
            })
            .collect()
    }
}

pub trait Level: Copy + PartialEq + Into<f64> + std::fmt::Debug {
    fn from_f64(level: f64) -> Self;
    fn from_bits(bits: u64) -> Self;
}
impl Level for f32 {
    fn from_f64(level: f64) -> Self {
        level as f32
    }
    fn from_bits(bits: u64) -> Self {
        f32::from_bits(bits as u32)
    }
}
impl Level for f64 {
    fn from_f64(level: f64) -> Self {
        level
    }
    fn from_bits(bits: u64) -> Self {
        f64::from_bits(bits)
    }
}

const EDGES: [f64; 32] = [
    f64::NAN,
    f64::INFINITY,
    f64::NEG_INFINITY,
    f64::MAX,
    f64::MIN,
    f64::MIN_POSITIVE,
    f64::from_bits(1),
    -0.0,
    0.0,
    0.999_999_999,
    -0.999_999_999,
    1.0,
    -1.0,
    -1.000_000_001,
    127.999,
    128.0,
    254.999_999,
    255.0,
    255.999_999_999,
    256.0,
    256.5,
    -256.5,
    65_535.5,
    -32_769.0,
    2_147_483_647.5,
    2_147_483_648.0,
    -2_147_483_648.0,
    -2_147_483_649.0,
    4_294_967_296.0,
    9_223_372_036_854_774_784.0,
    9_223_372_036_854_775_808.0,
    -9_223_372_036_854_775_808.0,
];
