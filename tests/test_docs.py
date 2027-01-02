"""Every Python example of the documentation runs, and sends to 127.0.0.1 only."""

import ast
import re
import runpy
import socket
from collections.abc import Iterator
from ipaddress import ip_address, ip_network
from pathlib import Path

import pytest
from hue_support import StrictOracle, oracle_executable

from led_protocols._sender import Wire, _on_wire

ROOT = Path(__file__).resolve().parents[1]
PAGES = [
    ROOT / "README.md",
    ROOT / "CONTRIBUTING.md",
    *sorted((ROOT / "docs").rglob("*.md")),
]
ON_GITHUB = "https://github.com/LedFx/led-protocols/blob/main/"
# For documentation (RFC 5737): no light of a reader, or of ours, has one of these.
EXAMPLE_ADDRESSES = ip_network("192.0.2.0/24")


def _examples() -> Iterator[tuple[str, str]]:
    """Where each example begins, and its code."""
    for page in PAGES:
        text = page.read_text(encoding="utf-8")
        for block in re.finditer(r"(?ms)^```python\n(.*?)^```$", text):
            line = text.count("\n", 0, block.start()) + 1
            yield f"{page.relative_to(ROOT).as_posix()}:{line}", block[1]


EXAMPLES = list(_examples())


def _to_loopback(code: str, port: int) -> str:
    """The example with a port of 127.0.0.1 in place of a light's address."""
    tree = ast.parse(code)
    for call in ast.walk(tree):
        if not isinstance(call, ast.Call):
            continue
        for value in [*call.args, *(keyword.value for keyword in call.keywords)]:
            if isinstance(value, ast.Constant) and _is_light(value.value):
                value.value = "127.0.0.1"
                call.keywords = [k for k in call.keywords if k.arg != "port"]
                call.keywords.append(ast.keyword("port", ast.Constant(port)))
    return ast.unparse(tree)


def _is_light(value: object) -> bool:
    if not isinstance(value, str):
        return False
    try:
        address = ip_address(value)
    except ValueError:
        return False
    assert address in EXAMPLE_ADDRESSES, f"an example would send to {address}"
    return True


def _run(
    code: str, port: int, directory: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def no_lookup(host: str) -> str:
        assert host == "127.0.0.1", f"an example would look up {host}"
        return host

    monkeypatch.setattr(socket, "gethostbyname", no_lookup)
    example = directory / "example.py"
    example.write_text(_to_loopback(code, port), encoding="utf-8")
    # E1.31 also sends to multicast groups, which are no argument of the example.
    with _on_wire(Wire(receiver=f"127.0.0.1:{port}")):
        runpy.run_path(str(example), run_name="__main__")


def test_the_examples_are_found() -> None:
    pages = {where.partition(":")[0] for where, _ in EXAMPLES}
    protocols = {
        page.relative_to(ROOT).as_posix()
        for page in PAGES
        if page.parent.name == "protocols"
    }
    assert pages >= {"README.md"} | protocols


@pytest.mark.parametrize(
    "code",
    [
        pytest.param(code, id=where)
        for where, code in EXAMPLES
        if "HueSender(" not in code
    ],
)
def test_an_example_runs(
    code: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as light:
        light.bind(("127.0.0.1", 0))
        light.settimeout(2)
        _run(code, light.getsockname()[1], tmp_path, monkeypatch)
        if "Sender(" in code or "Sender." in code:
            assert light.recv(65535), "the example sent nothing"


@pytest.mark.hue_oracle
@pytest.mark.parametrize(
    "code",
    [pytest.param(code, id=where) for where, code in EXAMPLES if "HueSender(" in code],
)
def test_the_hue_example_reaches_a_bridge(
    code: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    key = bytes.fromhex("00112233445566778899aabbccddeeff")
    with StrictOracle(oracle_executable(), b"application-identity", key) as bridge:
        _run(code, bridge.port, tmp_path, monkeypatch)
        message = bridge.receive(52 + 2 * 7, 2)
    red, blue = bytes([7, 255, 255, 0, 0, 0, 0]), bytes([12, 0, 0, 128, 128, 255, 255])
    assert message[:9] == b"HueStream"
    assert message[52:] == red + blue


def test_links_lead_to_files_that_exist() -> None:
    for page in PAGES:
        text = page.read_text(encoding="utf-8")
        for link in re.findall(r"\]\(([^)\s]+)\)", text):
            target, _, heading = link.partition("#")
            if target.startswith(ON_GITHUB):
                file = ROOT / target.removeprefix(ON_GITHUB)
            elif "://" in target:
                continue
            else:
                assert page.name != "README.md", f"PyPI can't follow {link}"
                file = page.parent / target if target else page
            # A source distribution leaves out what nobody needs to build or test.
            if file.parent == ROOT and not (ROOT / ".git").exists():
                continue
            assert file.is_file(), f"{page.name}: {link}"
            if heading:
                titles = re.findall(r"(?m)^#+ (.*)$", file.read_text(encoding="utf-8"))
                slugs = {
                    re.sub(r"[^\w\- ]", "", t.lower()).replace(" ", "-") for t in titles
                }
                assert heading in slugs, f"{page.name}: {link}"


# These pages have no sources yet. The mark is strict: a page that gets them has to leave
# this list.
WITHOUT_SOURCES = {
    "adalight",
    "awa",
    "govee",
    "hue",
    "lifx",
    "nanoleaf",
    "openrgb",
    "twinkly",
    "wiz",
    "yeelight",
}


@pytest.mark.parametrize(
    "page",
    [
        pytest.param(
            page,
            id=page.stem,
            marks=[pytest.mark.xfail(strict=True)]
            if page.stem in WITHOUT_SOURCES
            else [],
        )
        for page in sorted((ROOT / "docs/protocols").glob("*.md"))
        if page.stem != "rgb_gather"  # our own, for programs that gather the bytes
    ],
)
def test_a_protocol_names_its_sources(page: Path) -> None:
    last = page.read_text("utf-8").rpartition("\n## ")[2]
    assert last.startswith("Sources\n")
    assert "](http" in last
