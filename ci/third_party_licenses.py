"""Write LICENSE-THIRD-PARTY.txt: the licenses of what is compiled into a wheel.

It is one file for all wheels. What only some platforms get is marked. Crates have
no version in it, so an update changes the file only if a crate comes or goes, or
if a license text changes. `--check` fails if the file would change.

It needs Cargo and the crates' sources, which Cargo downloads if they are missing.
"""

import argparse
import json
import re
import subprocess
import textwrap
import tomllib
from collections import defaultdict
from collections.abc import Iterable, Iterator
from dataclasses import dataclass, field
from html import unescape
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FILE = ROOT / "LICENSE-THIRD-PARTY.txt"
# Rust's names for the targets in pyproject.toml. The Linux ones with two have a wheel for
# glibc and one for musl.
TRIPLES = {
    "linux-x86_64": ("x86_64-unknown-linux-gnu", "x86_64-unknown-linux-musl"),
    "linux-aarch64": ("aarch64-unknown-linux-gnu", "aarch64-unknown-linux-musl"),
    "linux-armv7l": ("armv7-unknown-linux-gnueabihf",),
    "windows-amd64": ("x86_64-pc-windows-msvc",),
    "macos-x86_64": ("x86_64-apple-darwin",),
    "macos-arm64": ("aarch64-apple-darwin",),
}
NAMES = re.compile(r"(un)?licen[cs]e|copying|copyright|notice", re.IGNORECASE)
# Crates that are published without their license files, and where those are here.
ELSEWHERE = {
    name: ROOT / "ci/licenses/rtc" for name in ("rtc-crypto", "rtc-dtls", "rtc-shared")
}
# The crates within Rust's standard library, on any of the platforms.
STANDARD_LIBRARY = {
    "addr2line",
    "adler2",
    "cfg-if",
    "gimli",
    "hashbrown",
    "libc",
    "memchr",
    "miniz_oxide",
    "object",
    "rustc-demangle",
    "windows-link",
}
# These come with it too, for tests and macros, and are not in a wheel.
NOT_LINKED = {"getopts", "rustc-literal-escaper"}
RULE = "=" * 80

HEADER = """\
Licenses of the software in led-protocols' wheels

The compiled part of a wheel, led_protocols/_native, contains the Rust crates and
the parts of Rust's standard library that are listed here. Each is under its own
license. The texts follow the lists. led-protocols' own are in LICENSE-MIT and
LICENSE-APACHE.

ci/third_party_licenses.py writes this file. Don't edit it.
"""


@dataclass
class Crate:
    name: str
    license: str
    targets: set[str] = field(default_factory=set)
    texts: set[str] = field(default_factory=set)


def run(*command: str) -> str:
    return subprocess.run(
        command, cwd=ROOT, check=True, stdout=subprocess.PIPE, encoding="utf-8"
    ).stdout


def tidy(text: str) -> str:
    """The text without differences that nobody sees."""
    lines = [line.rstrip() for line in text.expandtabs().splitlines()]
    return "\n".join(lines).strip("\n") + "\n"


def licenses_in(folder: Path) -> Iterator[str]:
    """Also those of code that a crate has copied, in folders below."""
    for path in sorted(folder.rglob("*")):
        if NAMES.match(path.name) and path.suffix != ".rs" and path.is_file():
            yield tidy(path.read_text(encoding="utf-8"))


def linked_crates() -> list[Crate]:
    """What Cargo links into the extension on each platform."""
    manifest = ("--locked", "--manifest-path", "native/Cargo.toml")
    metadata = json.loads(run("cargo", "metadata", "--format-version=1", *manifest))
    packages = {(p["name"], p["version"]): p for p in metadata["packages"]}
    project = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    crates: dict[str, Crate] = {}
    for target in (t["target"] for t in project["tool"]["release-ci"]["targets"]):
        tree = run(
            *("cargo", "tree", *manifest),
            *(f"--target={triple}" for triple in TRIPLES[target]),
            # Without what only runs during the build.
            *("--edges", "normal,no-proc-macro", "--prefix", "none"),
            *("--format", "{p}"),
        )
        # An empty line parts the trees of two targets.
        for line in sorted(set(tree.splitlines()) - {""}):
            name, version = line.split()[:2]
            package = packages[name, version.removeprefix("v")]
            if package["source"] is None:
                continue  # led-protocols itself
            crate = crates.setdefault(name, Crate(name, package["license"]))
            crate.targets.add(target)
            folder = ELSEWHERE.get(name, Path(package["manifest_path"]).parent)
            crate.texts.update(licenses_in(folder))
    return sorted(crates.values(), key=lambda crate: crate.name)


def standard_library() -> tuple[list[str], list[Crate], set[str]]:
    """What Rust's own list says of its tree, the crates it took, and its licenses."""
    sysroot = Path(run("rustc", "--print", "sysroot").strip())
    docs = sysroot / "share/doc/rust"
    page = (docs / "COPYRIGHT-library.html").read_text(encoding="utf-8")
    in_tree = page.split('<h2 id="in-tree-files">')[1].split("<h2 ")[0]
    lines: list[str] = []
    texts: set[str] = set()
    for name, value in re.findall(r"<p>\s*<b>(.*?):</b>(.*?)</p>", in_tree, re.DOTALL):
        value = " ".join(unescape(re.sub("<.*?>", "", value)).split())
        if name == "File/Directory":
            lines.append("")
        if name != "Exceptions":
            lines.append(f"{name}: {value}".rstrip())
        if name == "License":
            found = (
                docs / f"licenses/{word}.txt" for word in re.findall(r"[\w.-]+", value)
            )
            texts |= {tidy(p.read_text(encoding="utf-8")) for p in found if p.exists()}

    crates: dict[str, Crate] = {}
    # The library's page lacks some of its crates. This one is for all of Rust.
    page = (docs / "COPYRIGHT.html").read_text(encoding="utf-8")
    for part in page.split("<h3>")[1:]:
        name = part.partition("</h3>")[0].split()[-1].rpartition("-")[0]
        terms = re.search(r"<b>License:</b>(.*?)</p>", part)
        crate = crates.setdefault(name, Crate(name, terms[1].strip() if terms else ""))
        notices = re.findall(r"<pre>\n(.*?)</pre>", part, re.DOTALL)
        crate.texts.update(tidy(unescape(notice)) for notice in notices)
    compiled = {
        path.name.removeprefix("lib").rpartition("-")[0].replace("_", "-")
        for path in sysroot.glob("lib/rustlib/*/lib/*.rlib")
    }
    listed = {name for name in crates if name.replace("_", "-") in compiled}
    if new := listed - STANDARD_LIBRARY - NOT_LINKED:
        raise SystemExit(f"Rust's standard library has more crates: {sorted(new)}")
    return lines, [crates[name] for name in sorted(STANDARD_LIBRARY)], texts


def listing(crates: Iterable[Crate]) -> Iterator[str]:
    for crate in crates:
        if not (crate.license and crate.texts):
            raise SystemExit(f"{crate.name} has no license text: add it to ELSEWHERE")
        only = ""
        if crate.targets and crate.targets != set(TRIPLES):
            only = f", only in {', '.join(t for t in TRIPLES if t in crate.targets)}"
        yield f"{crate.name} ({crate.license}){only}"


def document() -> str:
    crates = linked_crates()
    in_tree, std_crates, std_texts = standard_library()
    users: dict[str, set[str]] = defaultdict(set)
    for crate in (*crates, *std_crates):
        for text in crate.texts:
            users[text].add(crate.name)
    for text in std_texts:
        users[text].add("Rust's standard library")
    parts = [HEADER, RULE, "Crates from https://crates.io", "", *listing(crates), ""]
    parts += [RULE, "Rust's standard library, https://github.com/rust-lang/rust"]
    parts += [*in_tree, "", "Crates within it:", "", *listing(std_crates), ""]
    for text, names in sorted(
        users.items(), key=lambda item: (sorted(item[1]), item[0])
    ):
        parts += [RULE, *textwrap.wrap(", ".join(sorted(names)), 80), "", text]
    return "\n".join(parts)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="write nothing")
    check = parser.parse_args().check
    made = document()
    if check:
        if not FILE.exists() or FILE.read_text(encoding="utf-8") != made:
            raise SystemExit(f"{FILE.name} is old: run ci/third_party_licenses.py")
    else:
        FILE.write_text(made, encoding="utf-8", newline="\n")


if __name__ == "__main__":
    main()
