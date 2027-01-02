//! `python calls.py` with the extension built in.

fn main() {
    let calls = led_protocols::fuzz::embed::Calls::start();
    calls.main(std::env::args().skip(1).collect());
}
