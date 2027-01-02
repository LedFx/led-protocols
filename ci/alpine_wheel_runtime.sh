#!/bin/sh
# Runs inside python:alpine against the built musllinux wheels: installs the one for its
# Python, and runs the smokes and the test suite.
# Usage: alpine_wheel_runtime.sh <checkout>
set -eu
src=$1
python -m venv /opt/sender-venv
python=/opt/sender-venv/bin/python
# As users install it. The image has neither a compiler nor libgcc, which the wheel must do
# without.
"$python" -m pip install -q --only-binary :all: numpy pytest hypothesis
"$python" -m pip install -q --no-index --only-binary :all: --find-links "$src/wheelhouse" led-protocols
"$python" -m pip list
cd /tmp
"$python" -I "$src/ci/native_wheel_smoke.py"
"$python" -I "$src/ci/hue_wheel_smoke.py"

# For the tests: the original code of some lights is C++, the Hue oracle needs OpenSSL, and
# the network namespaces ip and tc.
apk add -q g++ musl-dev openssl openssl-dev iproute2
"$python" "$src/ci/build_hue_oracle.py" --output /tmp/hue-oracle --github-env /tmp/hue-oracle.env
. /tmp/hue-oracle.env
export HUE_ORACLE HUE_OPENSSL LEDFX_REQUIRE_HUE_INTEROP LEDFX_REQUIRE_NETWORK_NAMESPACE=1
"$python" -I -m pytest -p no:cacheprovider "$src/tests" -m "not native_probe" -q -rs
