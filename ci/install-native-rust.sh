#!/usr/bin/env bash
# Runs only inside the immutable manylinux and musllinux wheel containers.
set -euo pipefail
libc=gnu
[ ! -e "/lib/ld-musl-$(uname -m).so.1" ] || libc=musl
case "$(uname -m)-$libc" in
  x86_64-gnu) host=x86_64-unknown-linux-gnu digest=20a06e644b0d9bd2fbdbfd52d42540bdde820ea7df86e92e533c073da0cdd43c ;;
  x86_64-musl) host=x86_64-unknown-linux-musl digest=e6599a1c7be58a2d8eaca66a80e0dc006d87bbcf780a58b7343d6e14c1605cb2 ;;
  aarch64-gnu) host=aarch64-unknown-linux-gnu digest=e3853c5a252fca15252d07cb23a1bdd9377a8c6f3efa01531109281ae47f841c ;;
  aarch64-musl) host=aarch64-unknown-linux-musl digest=a97c8f56d7462908695348dd8c71ea6740c138ce303715793a690503a94fc9a9 ;;
  # A 32-bit container on an AArch64 kernel can report armv8l.
  armv7l-gnu | armv8l-gnu) host=armv7-unknown-linux-gnueabihf digest=3b8daab6cc3135f2cd4b12919559e6adaee73a2fbefb830fadf0405c20231d61 ;;
  *) exit 1 ;;
esac
# The version cargo uses in this project: any other would be a second download.
channel=$(sed -n 's/^channel *= *"\([^"]*\)".*/\1/p' "$(dirname "$0")/../rust-toolchain.toml")
mkdir -p /tmp/ledfx-native-rust
curl --fail --silent --show-error --location \
  "https://static.rust-lang.org/rustup/archive/1.28.2/$host/rustup-init" \
  --output /tmp/ledfx-native-rust/rustup-init
echo "$digest  /tmp/ledfx-native-rust/rustup-init" | sha256sum --check
chmod +x /tmp/ledfx-native-rust/rustup-init
/tmp/ledfx-native-rust/rustup-init -y --no-modify-path --profile minimal --default-toolchain "$channel" --default-host "$host"
# On musl Rust links libgcc_s, for its unwinder. Alpine's Python images don't have it, so
# auditwheel would put a copy of that library into each wheel. Link GCC's static one.
if [[ "$libc" == musl ]]; then
  echo 'INPUT(-lgcc_eh -lgcc)' > "$(gcc -print-file-name=libgcc_s.so)"
fi
