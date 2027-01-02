"""An OSC server whose methods are the levels of LEDs.

After the OpenSound Control 1.0 specification: the types and the strings of "OSC
Syntax", bundles, and the patterns of "OSC Message Dispatching and Pattern Matching". With
encoding="utf-8" it reads strings as python-osc does, in get_string().
"""

import re
import struct
from collections.abc import Sequence

Argument = int | float | str | bytes | bool | None


class Discard(Exception):
    """Why the server drops a packet."""


def osc_string(data: bytes, at: int, encoding: str = "ascii") -> tuple[str, int]:
    """ASCII, or what the server takes instead, a zero, and up to three more zeros to a multiple of four bytes."""
    end = data.find(0, at)
    after = (end + 4) & ~3
    if end < 0 or after > len(data) or any(data[end:after]):
        raise Discard("a string without its zeros")
    try:
        return data[at:end].decode(encoding), after
    except UnicodeDecodeError:
        raise Discard(f"a string that isn't {encoding}") from None


def arguments_of(tags: str, data: bytes, at: int) -> list[Argument]:
    """Arrays are open brackets in the tags only, so their items come one by one."""
    found: list[Argument] = []
    sizes = {"i": ">i", "f": ">f", "h": ">q", "t": ">Q", "d": ">d"}
    depth = 0
    for tag in tags:
        if tag in sizes:
            size = struct.calcsize(sizes[tag])
            if at + size > len(data):
                raise Discard("fewer arguments than type tags")
            found.append(struct.unpack_from(sizes[tag], data, at)[0])
            at += size
        elif tag in "sS":
            text, at = osc_string(data, at)
            found.append(text)
        elif tag == "b":
            if at + 4 > len(data):
                raise Discard("fewer arguments than type tags")
            size = int.from_bytes(data[at : at + 4], "big", signed=True)
            after = at + 4 + (size + 3 & ~3)
            if size < 0 or after > len(data):
                raise Discard("a blob that is too long")
            found.append(data[at + 4 : at + 4 + size])
            at = after
        elif tag in "TFN":
            found.append({"T": True, "F": False, "N": None}[tag])
        elif tag in "[]":
            depth += 1 if tag == "[" else -1
            if depth < 0:
                raise Discard("an array that ends before it starts")
        else:
            raise Discard(f"unknown type {tag}")
    if depth:
        raise Discard("an array without its end")
    if at != len(data):
        raise Discard("more arguments than type tags")
    return found


def expression(pattern: str) -> re.Pattern[str]:
    """An address pattern. Nothing in it but "/" matches a "/"."""
    made, at = "", 0
    while at < len(pattern):
        letter = pattern[at]
        end = pattern.find({"[": "]", "{": "}"}.get(letter, letter), at + 1)
        if letter == "?":
            made += "[^/]"
        elif letter == "*":
            made += "[^/]*"
        elif letter == "[" and end > 0:
            inside = pattern[at + 1 : end]
            negated = inside.startswith("!")
            # Only a minus sign between two characters makes a range.
            letters = re.escape(inside[negated:]).replace(r"\-", "-")
            made += f"[{'^/' if negated else ''}{letters}]"
            at = end
        elif letter == "{" and end > 0:
            choices = pattern[at + 1 : end].split(",")
            made += f"(?:{'|'.join(map(re.escape, choices))})"
            at = end
        else:
            made += re.escape(letter)
        at += 1
    return re.compile(made)


class OscServer:
    """Each address has a method that keeps the arguments of its last message."""

    def __init__(self, addresses: Sequence[str], encoding: str = "ascii") -> None:
        self.encoding = encoding
        self.refused: list[str] = []
        self.invoked: list[str] = []
        self.methods: dict[str, list[Argument]] = {name: [] for name in addresses}

    @property
    def leds(self) -> list[tuple[int, ...]]:
        """The numbers of all methods in their order, 1.0 being full."""
        levels = [
            round(value * 255)
            for arguments in self.methods.values()
            for value in arguments
            if isinstance(value, float)
        ]
        return [tuple(levels[i : i + 3]) for i in range(0, len(levels), 3)]

    def receive(self, data: bytes) -> None:
        try:
            self._packet(data)
        except Discard as reason:
            self.refused.append(str(reason))

    def _packet(self, data: bytes) -> None:
        if not data or len(data) % 4:
            raise Discard("a size that isn't a multiple of 4")
        if data.startswith(b"#bundle\0"):
            at = 16
            if len(data) < at:
                raise Discard("a bundle without a time")
            while at < len(data):
                size = int.from_bytes(data[at : at + 4], "big")
                if at + 4 + size > len(data):
                    raise Discard("a bundle with a part that is too long")
                self._packet(data[at + 4 : at + 4 + size])
                at += 4 + size
            return
        address, at = osc_string(data, 0, self.encoding)
        if not address.startswith("/"):
            raise Discard("an address without its slash")
        tags, at = osc_string(data, at) if at < len(data) else ("", at)
        if not tags.startswith(","):
            raise Discard("no type tags")
        arguments = arguments_of(tags[1:], data, at)
        pattern = expression(address)
        matching = [name for name in self.methods if pattern.fullmatch(name)]
        if not matching:
            raise Discard(f"no method {address}")
        for name in matching:
            self.methods[name] = arguments
            self.invoked.append(name)
