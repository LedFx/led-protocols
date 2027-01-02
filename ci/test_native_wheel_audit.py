"""Distribution audit must reject test or alternate-crypto payloads before repair."""

import subprocess
import sys
import zipfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
LICENSES = "led_protocols-1.0.dist-info/licenses/LICENSE-THIRD-PARTY.txt"


@pytest.mark.parametrize(
    "member",
    [
        "led_protocols/hue-oracle.exe",
        "tests/fixtures/hue/openssl_psk_server.c",
        "led_protocols/libssl.so.3",
        "led_protocols/libcrypto-3-x64.dll",
        "led_protocols/libmbedcrypto.dylib",
        "led_protocols/aws-lc.dll",
    ],
)
def test_audit_rejects_forbidden_wheel_payload(tmp_path: Path, member: str) -> None:
    wheel = tmp_path / "example.whl"
    with zipfile.ZipFile(wheel, "w") as archive:
        archive.writestr(member, b"test")
    result = subprocess.run(
        [sys.executable, str(ROOT / "ci/audit_native_wheels.py"), str(tmp_path)],
        capture_output=True,
        text=True,
        check=False,
        timeout=15,
    )
    assert result.returncode != 0
    assert "forbidden wheel member" in result.stderr


def test_audit_rejects_a_library_that_the_repair_added(tmp_path: Path) -> None:
    with zipfile.ZipFile(tmp_path / "example.whl", "w") as archive:
        archive.writestr("led_protocols/_native.test.so", b"not loaded")
        archive.writestr("led_protocols.libs/libgcc_s-0cd532bd.so.1", b"test")
    result = subprocess.run(
        [sys.executable, str(ROOT / "ci/audit_native_wheels.py"), str(tmp_path)],
        capture_output=True,
        text=True,
        check=False,
        timeout=15,
    )
    assert result.returncode != 0
    assert "libgcc_s-0cd532bd.so.1" in result.stderr


@pytest.mark.parametrize(
    "member", [".gitignore", "stray.py", "tests/conftest.py", "led_protocols.pth"]
)
def test_audit_rejects_a_stray_file_at_the_top_level(
    tmp_path: Path, member: str
) -> None:
    with zipfile.ZipFile(tmp_path / "example.whl", "w") as archive:
        archive.writestr("led_protocols/_native.test.so", b"not loaded")
        archive.write(ROOT / "LICENSE-THIRD-PARTY.txt", LICENSES)
        archive.writestr(member, b"*")
    result = subprocess.run(
        [sys.executable, str(ROOT / "ci/audit_native_wheels.py"), str(tmp_path)],
        capture_output=True,
        text=True,
        check=False,
        timeout=15,
    )
    assert result.returncode != 0
    assert f"don't belong in the wheel: ['{member}']" in result.stderr


@pytest.mark.parametrize("text", [None, b"of another build"])
def test_audit_wants_the_licenses_of_the_crates(
    tmp_path: Path, text: bytes | None
) -> None:
    with zipfile.ZipFile(tmp_path / "example.whl", "w") as archive:
        archive.writestr("led_protocols/_native.test.so", b"not loaded")
        if text is not None:
            archive.writestr(LICENSES, text)
    result = subprocess.run(
        [sys.executable, str(ROOT / "ci/audit_native_wheels.py"), str(tmp_path)],
        capture_output=True,
        text=True,
        check=False,
        timeout=15,
    )
    assert result.returncode != 0
    assert "LICENSE-THIRD-PARTY.txt" in result.stderr


def test_audit_missing_platform_tool_fails(tmp_path: Path) -> None:
    wheel = tmp_path / "example.whl"
    with zipfile.ZipFile(wheel, "w") as archive:
        archive.writestr("led_protocols/_native.test.so", b"not loaded")
        archive.write(ROOT / "LICENSE-THIRD-PARTY.txt", LICENSES)
    result = subprocess.run(
        [sys.executable, str(ROOT / "ci/audit_native_wheels.py"), str(tmp_path)],
        env={"PATH": ""},
        capture_output=True,
        text=True,
        check=False,
        timeout=15,
    )
    assert result.returncode != 0
    assert "required platform audit tool missing" in result.stderr
