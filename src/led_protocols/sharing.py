"""Lights that share universes: each has channels of its own."""

import threading
from collections.abc import Callable, Sized
from dataclasses import dataclass
from typing import TYPE_CHECKING, Protocol

from led_protocols import _native
from led_protocols._sender import _Output, override
from led_protocols._validation import _named_by_call
from led_protocols.frames import Frame


class UniverseLayout(Protocol):
    """What ArtNetLayout, E131Layout, DmxUsbProLayout and RawUniverse have in common."""

    @property
    def universes(self) -> tuple[int, ...]: ...

    @property
    def channel_positions(self) -> range:
        """All channels of the light, counted from the first one of universe 0."""
        ...

    @property
    def universe_size(self) -> int:
        """How many channels the light uses in a universe before it goes on in the
        next one."""
        ...


@dataclass(frozen=True)
class RawUniverse:
    """A universe whose channels the program sets itself: see add_universe()."""

    universe: int
    size: int = 512

    @property
    def universes(self) -> tuple[int, ...]:
        return (self.universe,)

    @property
    def channel_positions(self) -> range:
        first = self.universe * 512
        return range(first, first + self.size)

    @property
    def universe_size(self) -> int:
        return 512


class _NativePart(Protocol):
    def fill_common(self, frame: object) -> bool: ...
    def fill(self, frame: object) -> None: ...


class Part:
    """One light of a shared sender or of a DmxUsbProEncoder. Their add() makes one.

    layout is what it was added with, or a RawUniverse.
    """

    layout: UniverseLayout

    def __init__(
        self,
        layout: UniverseLayout,
        native: _NativePart,
        normalized: Callable[[Frame], Frame],
        remove: Callable[[], None],
    ) -> None:
        self.layout = layout
        self._native = native
        self._normalized = normalized
        self._remove = remove

    def fill(self, frame: Frame) -> None:
        """Put a frame into the light's channels of the next picture. Sends nothing.

        For a raw universe a frame has a level for each channel. Raises RuntimeError once
        the light is removed or the sender closed.
        """
        if not self._native.fill_common(frame):
            self._native.fill(self._normalized(frame))

    def remove(self) -> None:
        """Take the light out, which clears its channels.

        A shared sender turns them dark at once, and the other lights in their universes
        show their last picture once more. If this can't go out, it is logged, and the
        next send() or service() does it. A universe without another light goes dark three
        times, as a packet can get lost. In sACN that is at once, and then its stream
        ends. In Art-Net the second and third time are the next two pictures of send()
        or service(), or close().

        With a DmxUsbProEncoder the next encode() has them dark.

        A second call does nothing.
        """
        self._remove()


@_named_by_call
class _SharedSender(_Output):
    """What SharedArtNetSender and SharedE131Sender have in common."""

    # For adding and removing. The engine has a lock of its own.
    _lock: threading.Lock

    if TYPE_CHECKING:
        # Read-only, so that each can have its own types.
        @property
        @override
        def _engine(self) -> _native.ArtNetEngine | _native.Engine: ...

        # What is known of each light, by its native part.
        @property
        def _lights(self) -> Sized: ...

    def send(self) -> bool:
        """Send one picture of all lights. One without a new frame shows its last.

        False if no light has had a frame yet, and in sACN also if the picture was left
        out as unchanged. Raises what Sender.send() raises.
        """
        return self._engine.send()

    def _what(self) -> str:
        return f"{len(self._lights)} light{'' if len(self._lights) == 1 else 's'}"


class ChannelsTaken(ValueError):
    """Another light has some of the channels.

    layout is the other light's. In universe, the first one where the two meet, it has
    the channels from first to last, counted from 1.
    """

    def __init__(
        self, layout: UniverseLayout, universe: int, first: int, last: int
    ) -> None:
        super().__init__(f"channels {first} to {last} of universe {universe} are taken")
        self.layout = layout
        self.universe = universe
        self.first = first
        self.last = last


class UniverseSettingsDiffer(ValueError):
    """Another light has the universe with another sACN priority.

    layout is the other light's, and universe the first one where the two meet.
    """

    def __init__(self, layout: UniverseLayout, universe: int) -> None:
        super().__init__(f"universe {universe} has other settings already")
        self.layout = layout
        self.universe = universe


def channels_in(layout: UniverseLayout, universe: int) -> range:
    """The light's channels in a universe, counted from 1. Empty if it has none."""
    size = layout.universe_size
    before = universe * size
    positions = layout.channel_positions
    first = max(positions.start - before, 0) + 1
    return range(first, max(first, min(positions.stop - before, size) + 1))


def shared_universes(layout: UniverseLayout, other: UniverseLayout) -> range:
    return range(
        max(layout.universes[0], other.universes[0]),
        min(layout.universes[-1], other.universes[-1]) + 1,
    )


def check_can_share(layout: UniverseLayout, other: UniverseLayout) -> None:
    """Raise ChannelsTaken if both have a channel in common.

    Each goes on in the next universe after its own universe_size.
    """
    for universe in shared_universes(layout, other):
        mine, theirs = channels_in(layout, universe), channels_in(other, universe)
        if max(mine.start, theirs.start) < min(mine.stop, theirs.stop):
            raise ChannelsTaken(other, universe, theirs[0], theirs[-1])
