"""What a program imports: it is all public, it has a page, and no old name is left."""

import ast
import builtins
import importlib
import inspect
import re
from collections.abc import Callable, Iterator
from pathlib import Path
from types import ModuleType

import pytest

import led_protocols
from led_protocols import (
    ArtNetLayout,
    ColorOrder,
    DDPSender,
    DmxUsbProEncoder,
    DmxUsbProLayout,
    E131Layout,
    Frame,
    Host,
    LedProfile,
    OSCArguments,
    OSCSender,
    PacketType,
    Part,
    Sender,
    SharedArtNetSender,
    SharedE131Sender,
    TwinklySender,
    UDPRealtimeSender,
    WhiteMode,
    YeelightMethod,
    YeelightSender,
)

ROOT = Path(__file__).resolve().parents[1]
PACKAGE = Path(led_protocols.__file__).parent
MOVING = ROOT / "docs/moving-to-0.13.md"
PAGES = [
    ROOT / "README.md",
    ROOT / "CONTRIBUTING.md",
    *sorted(page for page in (ROOT / "docs").rglob("*.md") if page != MOVING),
]
MODULES = {
    path.stem: importlib.import_module(f"led_protocols.{path.stem}")
    for path in sorted(PACKAGE.glob("*.py"))
    if not path.stem.startswith("_")
}


def _trees() -> Iterator[tuple[str, ast.Module]]:
    for path in sorted(PACKAGE.glob("*.py")):
        yield path.stem, ast.parse(path.read_text("utf-8"))


def _own(module: ModuleType) -> dict[str, Callable[..., object]]:
    """The public classes and functions that a module itself has."""
    return {
        name: value
        for name, value in vars(module).items()
        if not name.startswith("_")
        and (inspect.isclass(value) or inspect.isfunction(value))
        and value.__module__ == module.__name__
    }


def test_a_typed_program_needs_no_private_import() -> None:
    """pyrefly checks the types here."""

    def lights(
        host: Host, order: ColorOrder, white: WhiteMode | None, packets: PacketType
    ) -> list[Sender]:
        arguments: OSCArguments = "one"
        profile: LedProfile = "RGBW"
        method: YeelightMethod = "set_scene"
        return [
            DDPSender(host, 1, color_order=order, white_mode=white),
            UDPRealtimeSender(host, 1, packet_type=packets, color_order=order),
            OSCSender(host, 1, arguments=arguments),
            TwinklySender(host, 1, token=bytes(8), led_profile=profile),
            YeelightSender(host, method=method),
        ]

    def add(output: SharedArtNetSender | SharedE131Sender, leds: int) -> Part:
        if isinstance(output, SharedArtNetSender):
            return output.add(ArtNetLayout(leds))
        return output.add(E131Layout(leds))

    for light in lights("127.0.0.1", "GRB", "zero", "DNRGB"):
        light.close()
    frame: Frame = bytes(3)
    outputs = SharedArtNetSender("127.0.0.1"), SharedE131Sender("127.0.0.1")
    parts = [
        *(add(output, 1) for output in outputs),
        DmxUsbProEncoder().add(DmxUsbProLayout(1)),
    ]
    for part in parts:
        part.fill(frame)
    for output in outputs:
        output.close()


def test_every_type_in_a_public_signature_is_public() -> None:
    for module, tree in _trees():
        if module not in MODULES:
            continue
        private = {
            alias.asname or alias.name
            for node in tree.body
            if isinstance(node, ast.ImportFrom) and "._" in (node.module or "")
            for alias in node.names
        }
        for where, hint in _public_hints(tree):
            if where == "Part.__init__":  # only add() makes one
                continue
            for name in {n.id for n in ast.walk(hint) if isinstance(n, ast.Name)}:
                assert not name.startswith("_"), f"{module}.{where}: {name}"
                if name in private:
                    assert name in led_protocols.__all__, f"{module}.{where}: {name}"


def _public_hints(tree: ast.Module) -> Iterator[tuple[str, ast.expr]]:
    """The annotations of public functions, methods and fields."""
    bodies = [("", tree.body)]
    bodies += [
        (f"{node.name}.", node.body)
        for node in tree.body
        if isinstance(node, ast.ClassDef) and not node.name.startswith("_")
    ]
    for prefix, body in bodies:
        for node in body:
            if isinstance(node, ast.FunctionDef):
                if node.name.startswith("_") and node.name != "__init__":
                    continue
                arguments = node.args
                hints = [
                    a.annotation
                    for a in (
                        *arguments.posonlyargs,
                        *arguments.args,
                        *arguments.kwonlyargs,
                    )
                ]
                for hint in [*hints, node.returns]:
                    if hint is not None:
                        yield prefix + node.name, hint
            elif isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name):
                if not node.target.id.startswith("_"):
                    yield prefix + node.target.id, node.annotation


def test_every_public_name_has_a_page() -> None:
    text = "\n".join(page.read_text("utf-8") for page in PAGES)
    names = set(led_protocols.__all__)
    for module in MODULES.values():
        names |= _own(module).keys()
    without = {name for name in names if not re.search(rf"\b{name}\b", text)}
    assert not without


def _names_of_today() -> set[str]:
    """Every public name of a module or a class, and every setting."""
    names = {"led_protocols", *led_protocols.__all__, *MODULES}
    for module in MODULES.values():
        names |= {name for name in vars(module) if not name.startswith("_")}
        for value in _own(module).values():
            names |= set(inspect.signature(value).parameters)
            if inspect.isclass(value):
                names |= {name for name in dir(value) if not name.startswith("_")}
                for member in vars(value).values():
                    if inspect.isfunction(member):
                        names |= set(inspect.signature(member).parameters)
    return names


def _old_names() -> set[str]:
    """What the page on moving has on the left and the library has no more."""
    rows = re.findall(r"(?m)^\| (.*?) \| ", MOVING.read_text("utf-8"))
    code = " ".join(span for row in rows for span in re.findall(r"`([^`]*)`", row))
    settings = set(re.findall(r"\b([a-z_]+)=", code))
    words = set(re.findall(r"\b(?:[A-Za-z0-9]+_[a-z_]+|[A-Z]\w*[a-z]\w*)\b", code))
    values = set(re.findall(r'"[A-Z]\w*[a-z]"', code))
    words -= {value.strip('"') for value in values}
    return (settings | words | values) - _names_of_today() - set(dir(builtins))


def test_no_old_name_is_left() -> None:
    old = _old_names()
    assert old >= {
        "ArtNetPart",
        "ChannelLayout",
        "channel_count",
        "destination",
        "minimise_traffic",
        "packet_senders",
        "rgb_order",
        '"Zero"',
    }
    texts = {page.name: page.read_text("utf-8") for page in PAGES}
    for module, tree in _trees():
        # Docstrings, messages and all other strings.
        strings = [
            node.value
            for node in ast.walk(tree)
            if isinstance(node, ast.Constant) and isinstance(node.value, str)
        ]
        texts[f"{module}.py"] = "\n".join(strings)
    for path in sorted((ROOT / "native/src").rglob("*.rs")):
        strings = re.findall('"[^"\n]*"', path.read_text("utf-8"))
        texts[path.name] = "\n".join(strings)
    for name in sorted(old):
        # A plain word, such as "destination", is only a name where it is used as one.
        plain = re.fullmatch("[a-z]+", name)
        pattern = (
            rf"\b{name}=|`{name}`|(?m:^ *{name}:)" if plain else rf"(?<!\w){name}(?!\w)"
        )
        for where, text in texts.items():
            found = re.search(pattern, text)
            assert not found, f"{where}: {found and found[0]}"


@pytest.mark.parametrize("name", led_protocols.__all__)
def test_a_name_can_be_imported(name: str) -> None:
    assert hasattr(led_protocols, name)
