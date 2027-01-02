//! OSC packet layout. Setup paths are already Python str.format-expanded UTF-8.
//! After the specification of OSC 1.0 of 26 March 2002.

/// What goes out for each byte: 0 to 1, as a big-endian float.
const LEVELS: [[u8; 4]; 256] = {
    let mut levels = [[0; 4]; 256];
    let mut n = 0;
    while n < 256 {
        levels[n] = ((n as f64 / 255.0) as f32).to_be_bytes();
        n += 1;
    }
    levels
};

pub struct Layout {
    pub packets: Vec<Vec<u8>>,
    offsets: Vec<usize>,
    width: usize,
}
impl Layout {
    pub fn new(count: usize, mode: &str, paths: Vec<Vec<u8>>) -> Result<Self, &'static str> {
        let (width, tags) = match mode {
            "one" => (3, ",[fff]".to_owned()),
            "three" => (3, ",fff".to_owned()),
            "three_addresses" => (1, ",f".to_owned()),
            "all" => (count, format!(",{}", "[fff]".repeat(count / 3))),
            _ => return Err("invalid OSC arguments"),
        };
        if paths.len() != count / width {
            return Err("incorrect OSC path count");
        }
        let mut packets = Vec::with_capacity(paths.len());
        let mut offsets = Vec::with_capacity(paths.len());
        for path in paths {
            if path.first() != Some(&b'/')
                || path.contains(&0)
                || std::str::from_utf8(&path).is_err()
            {
                return Err("invalid OSC address");
            }
            let mut p = path;
            p.resize((p.len() + 4) & !3, 0);
            p.extend_from_slice(tags.as_bytes());
            p.resize((p.len() + 4) & !3, 0);
            offsets.push(p.len());
            p.resize(p.len() + width * 4, 0);
            if p.len() > 65507 {
                return Err("OSC datagram exceeds UDP ceiling");
            }
            packets.push(p);
        }
        Ok(Self {
            packets,
            offsets,
            width,
        })
    }
    pub fn pack(&mut self, levels: &[u8]) {
        for ((packet, &offset), levels) in self
            .packets
            .iter_mut()
            .zip(&self.offsets)
            .zip(levels.chunks_exact(self.width))
        {
            for (slot, &level) in packet[offset..]
                .as_chunks_mut::<4>()
                .0
                .iter_mut()
                .zip(levels)
            {
                *slot = LEVELS[usize::from(level)];
            }
        }
    }
}
