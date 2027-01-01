"""What every simulated light has. Each is made from its receiver's own source."""

from typing import Protocol


class Light(Protocol):
    """A light that shows what it is sent, as its own software would."""

    @property
    def leds(self) -> list[tuple[int, ...]]:
        """The levels that each LED shows now, in the order of the light."""
        ...

    @property
    def refused(self) -> list[str]:
        """Why it refused what it didn't take, oldest first."""
        ...

    def receive(self, data: bytes) -> None:
        """Take one datagram, or the next bytes of a stream, in any pieces."""
        ...
