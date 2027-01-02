use std::process::Command;

fn main() {
    pyo3_build_config::use_pyo3_cfgs();
    let rustc = std::env::var("RUSTC").expect("Cargo supplies RUSTC");
    let output = Command::new(rustc)
        .arg("--version")
        .output()
        .expect("query build compiler");
    assert!(output.status.success());
    let version = String::from_utf8(output.stdout).expect("rustc version is UTF-8");
    println!("cargo:rustc-env=LEDFX_RUSTC_VERSION={}", version.trim());
    println!(
        "cargo:rustc-env=LEDFX_BUILD_PROFILE={}",
        std::env::var("PROFILE").expect("Cargo supplies PROFILE")
    );
    // Set by cargo-fuzz: see fuzz/.
    println!("cargo:rustc-check-cfg=cfg(fuzzing)");
    println!("cargo:rerun-if-changed=build.rs");
}
