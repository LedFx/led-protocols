"""Records what diyHue's own reader makes of a stream.

    python tests/reference/hue/record.py path/to/diyHue

It writes recorded.txt, a line for each stream: its pieces in hexadecimal digits with a
space between them, a "=", and the messages that the reader finds. Each message has its
sequence number, its area, and its channels with their three numbers.
"""

import importlib.util
import random
import sys
from pathlib import Path

HERE = Path(__file__).parent
AREA = b"12345678-1234-1234-1234-123456789abc"


def message(chance: random.Random) -> bytes:
    """A message as the maker's documentation has it, and some that are damaged."""
    made = bytearray(b"HueStream\2\0")
    made += bytes([chance.randrange(256), 0, 0, 0, 0]) + AREA
    for channel in range(chance.choice((1, 2, 10, 20))):
        made += bytes([channel]) + chance.randbytes(6)
    if chance.random() < 0.2:
        made[chance.choice((0, 8, 9, 20))] = chance.randrange(256)
    if chance.random() < 0.2:
        del made[chance.randrange(len(made)) :]
    if chance.random() < 0.2:
        made += chance.randbytes(chance.randrange(9))
    return bytes(made)


def main(diyhue: Path) -> None:
    path = diyhue / "BridgeEmulator" / "services" / "entertainment_stream.py"
    found = importlib.util.spec_from_file_location("entertainment_stream", path)
    assert found and found.loader
    original = importlib.util.module_from_spec(found)
    found.loader.exec_module(original)
    chance = random.Random(1)
    lines = []
    for _ in range(60):
        stream = b"".join(message(chance) for _ in range(chance.randrange(1, 6)))
        reader = original.FrameReader()
        pieces: list[bytes] = []
        frames: list[bytes] = []
        while stream:
            size = chance.choice((9, 60, 200, 2000))
            pieces.append(stream[:size])
            frames += reader.feed(stream[:size])
            stream = stream[size:]
        # Version 1 has another layout, and the simulator doesn't read it.
        if any(frame[9] != 2 for frame in frames):
            continue
        words = [piece.hex() for piece in pieces] + ["="]
        for frame in frames:
            _, sequence, area, channels = original.parse_v2(frame)
            colors = ",".join(":".join(map(str, channel)) for channel in channels)
            words.append(f"{sequence};{area.hex()};{colors}")
        lines.append(" ".join(words) + "\n")
    (HERE / "recorded.txt").write_text("".join(lines), encoding="ascii", newline="\n")


if __name__ == "__main__":
    main(Path(sys.argv[1]))
