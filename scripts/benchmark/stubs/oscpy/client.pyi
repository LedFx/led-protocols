from collections.abc import Sequence
from typing import Protocol

class _Socket(Protocol):
    def close(self) -> None: ...

class OSCClient:
    sock: _Socket
    def __init__(self, address: str, port: int) -> None: ...
    def send_message(self, osc_address: bytes, values: Sequence[object]) -> None: ...
