"""The one face of all senders."""

import socket
import time
from abc import ABC, abstractmethod
from collections.abc import Callable
from typing import TypeVar

from benchmark.pictures import Given

T = TypeVar("T")


class Nowhere:
    """Stands in for a library's socket when only the packets are to be made."""

    family = socket.AF_INET

    def sendto(self, data: bytes | bytearray, *_: object) -> int:
        return len(data)

    send = sendto

    def setsockopt(self, *_: object) -> None:
        pass

    def close(self) -> None:
        pass


def timed(
    send: Callable[[Given], object], frames: tuple[Given, Given], loops: int
) -> float:
    """Seconds for so many frames."""
    begin = time.perf_counter()
    for loop in range(loops):
        send(frames[loop % 2])
    return time.perf_counter() - begin


class Sender(ABC):
    # Frames that the library says it could not send, where it doesn't raise an error.
    failed = 0

    def run(self, work: Callable[[], T]) -> T:
        """Do work where the library wants to be called."""
        return work()

    @abstractmethod
    def send(self, frame: Given) -> None:
        """Make the packets of a frame and give them to the socket."""

    def time(self, frames: tuple[Given, Given], loops: int) -> float:
        """Seconds for so many frames."""
        return timed(self.send, frames, loops)

    @abstractmethod
    def close(self) -> None: ...
