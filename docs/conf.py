"""Builds the website from these pages and the ones in ELSEWHERE: mise run docs."""

import os
import re
import tomllib
from collections.abc import Callable
from pathlib import Path
from typing import Protocol

DOCS = Path(__file__).resolve().parent
ROOT = DOCS.parent
# A published version leads to the files of its own commit.
COMMIT = os.environ.get("READTHEDOCS_GIT_COMMIT_HASH", "main")
REPOSITORY = "https://github.com/LedFx/led-protocols/blob/"
# The pages of the website that are files outside of docs/.
ELSEWHERE = {
    ROOT / "README.md": "index.md",
    ROOT / "CONTRIBUTING.md": "contributing.md",
    ROOT / "BENCHMARKS.md": "benchmarks.md",
}

project = "led-protocols"
author = "LedFx Developers"
copyright = author
with (ROOT / "pyproject.toml").open("rb") as settings:
    version = release = tomllib.load(settings)["project"]["version"]

extensions = ["myst_parser", "sphinx_copybutton", "sphinx_design"]
# What GitHub does with Markdown, so that a page means the same in both places.
myst_enable_extensions = ["linkify"]
myst_linkify_fuzzy_links = False
myst_heading_anchors = 4

html_theme = "furo"
html_title = project
html_logo = "_static/logo/icon.svg"
html_favicon = "_static/logo/favicon.ico"
html_baseurl = os.environ.get("READTHEDOCS_CANONICAL_URL", "")
html_static_path = ["_static"]
html_css_files = ["site.css"]
html_show_sourcelink = False
html_copy_source = False


def _colors(
    background: str, card: str, border: str, text: str, muted: str, accent: str
) -> dict[str, str]:
    """Furo's variables, with the colors of LedFx's page."""
    return {
        "font-stack": "'Geist Variable', system-ui, sans-serif",
        "color-background-primary": background,
        "color-background-secondary": card,
        "color-background-border": border,
        "color-sidebar-item-background--hover": border,
        "color-foreground-primary": text,
        "color-sidebar-link-text": text,
        "color-sidebar-link-text--top-level": text,
        "color-foreground-secondary": muted,
        "color-foreground-muted": muted,
        "color-brand-primary": accent,
        "color-brand-content": accent,
        "color-brand-visited": accent,
    }


html_theme_options = {
    "light_css_variables": _colors(
        background="oklch(1 0 0)",
        card="oklch(0.98 0.002 250)",
        border="oklch(0.89 0.005 250)",
        text="oklch(0.21 0.008 255)",
        muted="oklch(0.49 0.012 255)",
        accent="oklch(0.52 0.115 65)",
    ),
    "dark_css_variables": _colors(
        background="oklch(0.175 0.005 255)",
        card="oklch(0.215 0.006 255)",
        border="oklch(0.31 0.008 255)",
        text="oklch(0.955 0.003 250)",
        muted="oklch(0.715 0.012 255)",
        accent="oklch(0.83 0.14 78)",
    ),
}


def _for_the_website(file: Path) -> str:
    """The file's text, its links leading to pages of the website where there is one.

    In the README they lead to GitHub, as PyPI needs it, and in docs/ also to files that
    only the repository has.
    """

    def link(match: re.Match[str]) -> str:
        target, hash_, heading = match[2].partition("#")
        if target.startswith(REPOSITORY + "main/"):
            path = ROOT / target.removeprefix(REPOSITORY + "main/")
        elif not target or ":" in target:
            return match[0]
        else:
            path = (file.parent / target).resolve()
        if path in ELSEWHERE:
            target = "/" + ELSEWHERE[path]
        elif path.is_relative_to(DOCS):
            target = "/" + path.relative_to(DOCS).as_posix()
        elif path.exists():
            target = f"{REPOSITORY}{COMMIT}/{path.relative_to(ROOT).as_posix()}"
        # Sphinx complains of any other.
        return match[1] + target + hash_ + heading

    text = file.read_text("utf-8")
    return re.sub(r"(?m)(\]\(|^\[[^\]]+\]: )([^)\s]+)", link, text)


def _read(_app: object, page: str, source: list[str]) -> None:
    file = DOCS / f"{page}.md"
    for outside, name in ELSEWHERE.items():
        if name == file.name:
            include = f"```{{include}} ../{outside.name}\n```\n"
            assert include in source[0]
            source[0] = source[0].replace(include, _for_the_website(outside))
            return
    source[0] = _for_the_website(file)


class _Sphinx(Protocol):
    def connect(
        self, event: str, callback: Callable[[object, str, list[str]], None]
    ) -> int: ...


def setup(app: _Sphinx) -> None:
    app.connect("source-read", _read)
