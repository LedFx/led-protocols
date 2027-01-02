//! For Miri, which doesn't know IP_MULTICAST_TTL: a copy of the transport that doesn't set it.
//! Everything else uses the library's own file.
use std::{env, fs, path::Path};

fn main() {
    let sources = Path::new(&env::var("CARGO_MANIFEST_DIR").unwrap()).join("../../src");
    let source = sources.join("transport.rs");
    println!("cargo:rerun-if-changed=build.rs");
    println!("cargo:rerun-if-changed={}", source.display());
    if env::var_os("CARGO_CFG_MIRI").is_none() {
        return;
    }
    let mut text = fs::read_to_string(source).unwrap();
    let tests = sources.join("../tests/transport.rs");
    for (old, new) in [
        ("    socket.set_multicast_ttl_v4(1)?;\n", String::new()),
        ("\"../tests/transport.rs\"", format!("{tests:?}")),
        // An included file can't begin with the comment of a module.
        ("//! Protocol", "// Protocol".to_owned()),
    ] {
        assert_eq!(text.matches(old).count(), 1, "{old:?} isn't there once");
        text = text.replace(old, &new);
    }
    let copy = Path::new(&env::var("OUT_DIR").unwrap()).join("transport.rs");
    fs::write(copy, text).unwrap();
}
