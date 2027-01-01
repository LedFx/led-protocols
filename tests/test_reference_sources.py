"""Every simulated light says which source it is made from."""

import re
from pathlib import Path

import pytest

REFERENCE = Path(__file__).parent / "reference"
LIGHTS = sorted(
    path for path in REFERENCE.iterdir() if path.is_dir() and path.name[0] not in "._"
)
FIELDS = ("Source", "License", "Covers", "Checked by", "Leaves out")


def field(text: str, name: str) -> str:
    found = re.search(rf"^- {name}: (.+)$", text, re.MULTILINE)
    assert found, f"SOURCE.md has no line '- {name}: ...'"
    return found[1]


@pytest.mark.parametrize("light", LIGHTS, ids=lambda path: path.name)
def test_a_simulator_names_its_source(light: Path) -> None:
    text = (light / "SOURCE.md").read_text(encoding="utf-8")

    for name in FIELDS:
        field(text, name)
    assert "https://" in field(text, "Source")


@pytest.mark.parametrize("light", LIGHTS, ids=lambda path: path.name)
def test_a_simulator_uses_nothing_of_the_library(light: Path) -> None:
    for module in light.rglob("*.py"):
        text = module.read_text(encoding="utf-8")
        assert not re.search(r"^\s*(from|import) led_protocols", text, re.MULTILINE)
