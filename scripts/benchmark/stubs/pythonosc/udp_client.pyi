from collections.abc import Sequence
from typing import Protocol

class _Socket(Protocol):
    def close(self) -> None: ...

class SimpleUDPClient:
    _sock: _Socket
    def __init__(self, address: str, port: int) -> None: ...
    def send_message(self, address: str, value: Sequence[object]) -> None: ...
