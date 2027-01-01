"""Builds the original code of a receiver, for the tests that run it."""

import shutil
import subprocess
import sys
from collections.abc import Sequence
from pathlib import Path

import pytest


def build(
    sources: Sequence[Path],
    to: Path,
    *,
    include: Sequence[Path] = (),
    options: Sequence[str] = (),
) -> Path:
    """Compile C or C++ into one program. Skips the test without a compiler."""
    language = "c++" if any(path.suffix == ".cpp" for path in sources) else "cc"
    compiler = None if sys.platform == "win32" else shutil.which(language)
    if compiler is None:
        pytest.skip(f"the original code needs a Unix {language}")
    program = to / "original"
    subprocess.run(
        [
            compiler,
            "-O1",
            "-w",
            *options,
            *(f"-I{path}" for path in include),
            *map(str, sources),
            "-o",
            str(program),
        ],
        check=True,
        timeout=120,
    )
    return program
