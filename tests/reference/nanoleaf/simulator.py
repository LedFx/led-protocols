"""Nanoleaf panels that take colors over UDP, or as the text of an effect.

After the "Nanoleaf Light Panels Open API Documentation", sections 3.2.6.1 (animData)
and 3.2.6.2 (External Control).
"""

from collections.abc import Sequence


class NanoleafPanels:
    """Version 1 is for Light Panels, version 2 for Canvas and all later ones."""

    def __init__(self, version: int, panel_ids: Sequence[int]) -> None:
        self.refused: list[str] = []
        self.version = version
        self.panels: dict[int, tuple[int, ...]] = {
            panel: (0, 0, 0) for panel in panel_ids
        }
        # In tenths of a second. The white LED isn't in the picture: it is ignored.
        self.transitions: dict[int, int] = {}

    @property
    def leds(self) -> list[tuple[int, ...]]:
        return list(self.panels.values())

    def receive(self, data: bytes) -> None:
        """External Control: a datagram need not have all panels."""
        # The numbers of panels, the id and the time have two bytes in version 2,
        # which has no number of frames.
        wide = self.version
        size = 7 if wide == 1 else 8
        count = int.from_bytes(data[:wide], "big")
        if len(data) < wide or len(data) != wide + count * size:
            return self.refused.append("length")
        for at in range(wide, len(data), size):
            panel = data[at : at + size]
            if wide == 1 and panel[1] != 1:
                self.refused.append(f"{panel[1]} frames")
                continue
            color = panel[2:5]
            self._set(
                int.from_bytes(panel[:wide], "big"),
                tuple(color),
                int.from_bytes(panel[-wide:], "big"),
            )
        return None

    def receive_effect(self, text: str) -> None:
        """animData: the panels, and for each its id, its frames and R G B W T of each.

        The picture is the last frame of each panel, where a static effect ends.
        """
        try:
            numbers = [int(word) for word in text.split(" ")]
            last: list[tuple[int, ...]] = []
            at = 1
            for _ in range(numbers[0]):
                panel, frames = numbers[at : at + 2]
                if frames < 1:
                    return self.refused.append("no frame")
                at += 2 + 5 * frames
                last.append((panel, *numbers[at - 5 : at]))
            if at != len(numbers):
                return self.refused.append("length")
        except ValueError:
            return self.refused.append("length")
        for panel, red, green, blue, _, time in last:
            self._set(panel, (red, green, blue), time)
        return None

    def _set(self, panel: int, color: tuple[int, ...], transition: int) -> None:
        if panel not in self.panels:
            return self.refused.append(f"panel {panel}")
        if not all(0 <= level <= 255 for level in color):
            return self.refused.append("level")
        self.panels[panel] = color
        self.transitions[panel] = transition
        return None
