"""With the settings of 0.9.1, the senders send what 0.9.1 sends, byte for byte, but for
the digests that released_wire.py names."""

import json
from pathlib import Path

from released_wire import digests

RELEASED = Path(__file__).parent / "fixtures/released/0.9.1.json"


def test_the_bytes_of_0_9_1() -> None:
    released: dict[str, str] = json.loads(RELEASED.read_text(encoding="utf-8"))
    now = digests()
    assert released.keys() - now.keys() == {"ddp 1444 channels"}
    assert [name for name in now if now[name] != released[name]] == []
