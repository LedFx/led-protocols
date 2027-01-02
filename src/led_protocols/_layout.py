"""The channels that a light has in its universes: what all such protocols share."""

from dataclasses import KW_ONLY, dataclass
from typing import ClassVar

from led_protocols._sender import ColorOrder, WhiteMode, _light_colors
from led_protocols._validation import _integer, _placement


@dataclass(frozen=True)
class _Layout:
    """The channels of one light, and what it wants in them.

    pixel_count: the LEDs in a frame.
    start_channel: the light's first channel in its first universe, counted from 1.
    universe_size: the channels that it uses in a universe before it goes on in the next
    one. 510 are 170 whole LEDs.
    pixels_per_device, pre_amble, post_amble: for a light of several devices in a row.
    The ambles are bytes that stand before and after each group of so many LEDs, or
    before and after all of them with 0 or with more than there are. An incomplete
    last group is left out.
    color_order, white_mode: those of DDPSender.
    """

    # The universes that the protocol has, and the last start_channel, if there is one.
    _universes: ClassVar[range]
    _last_start: ClassVar[int] = 512

    pixel_count: int
    _: KW_ONLY
    universe: int = 0
    start_channel: int = 1
    universe_size: int = 510
    pixels_per_device: int = 0
    pre_amble: bytes = b""
    post_amble: bytes = b""
    color_order: ColorOrder = "RGB"
    white_mode: WhiteMode | None = None

    def __post_init__(self) -> None:
        first, last = self._universes[0], self._universes[-1]
        _integer(self.pixel_count, "pixel_count", 1, len(self._universes) * 512)
        _integer(self.universe, "universe", first, last)
        _integer(self.start_channel, "start_channel", 1, self._last_start)
        _integer(self.universe_size, "universe_size", 1, 512)
        _placement(self.pixels_per_device, self.pre_amble, self.post_amble)
        _light_colors(self.color_order, self.white_mode)
        self._check_end()

    def _check_end(self) -> None:
        if self._last_universe not in self._universes:
            raise ValueError(f"the light goes on beyond universe {self._universes[-1]}")

    @property
    def universes(self) -> tuple[int, ...]:
        return tuple(range(self.universe, self._last_universe + 1))

    @property
    def channel_positions(self) -> range:
        """All channels of the light, counted from the first one of universe 0."""
        each = self.pixels_per_device
        group = each if 0 < each <= self.pixel_count else self.pixel_count
        leds = group * (3 if self.white_mode is None else 4)
        groups = self.pixel_count // group
        first = self.universe * self.universe_size + self.start_channel - 1
        size = groups * (len(self.pre_amble) + leds + len(self.post_amble))
        return range(first, first + size)

    @property
    def _last_universe(self) -> int:
        return (self.channel_positions.stop - 1) // self.universe_size

    @property
    def _levels_each(self) -> int:
        """How many levels a frame has for each LED."""
        return 4 if self.white_mode == "given" else 3
