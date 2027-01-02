"""With the settings of an earlier version, the senders send what it sent, byte for byte, but
for the digests that released_wire.py names. With the defaults they do so too, but for what
docs/moving-to-0.13.md names."""

import json
from functools import partial
from pathlib import Path

from released_wire import DEFAULTS, SYNC_UNIVERSE, digests, packets

RELEASED = Path(__file__).parent / "fixtures/released"
# The senders whose defaults are others than in 0.12.0, and those of 0.12.0.
OTHER_DEFAULTS: dict[str, dict[str, object]] = {
    "E1.31": {"sync_universe": SYNC_UNIVERSE},
    "HyperHDR": {"keepalive_interval": 5.0},
    "OSC": {"keepalive_interval": None},
}


def test_the_bytes_of_0_9_1() -> None:
    released: dict[str, str] = json.loads((RELEASED / "0.9.1.json").read_text("utf-8"))
    now = digests()
    assert released.keys() - now.keys() == {"ddp 1444 channels"}
    assert [name for name in now if now[name] != released[name]] == []


def test_the_defaults_of_0_12_0() -> None:
    text = (RELEASED / "0.12.0.json").read_text("utf-8")
    released: dict[str, dict[str, object]] = json.loads(text)
    assert released.keys() == DEFAULTS.keys()
    others = {
        name
        for name, make in DEFAULTS.items()
        if packets(make) != released[name]["packets"]
    }
    assert others == OTHER_DEFAULTS.keys()
    for name, settings in OTHER_DEFAULTS.items():
        make = partial(DEFAULTS[name], **settings)
        assert packets(make) == released[name]["packets"], name
