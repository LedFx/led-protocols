# Simulated lights

Each folder holds a light of one protocol, as the light's own software reads the
wire. A test sends it what a sender or an encoder of this library makes, and looks
at the LEDs it then shows. So a mistake in how the library reads a protocol can't
hide in a test that makes the same mistake.

## Rules

- **The source decides.** A simulator is made from the receiver's own source, or from
  the maker's specification where the source isn't public. Never from this library, from
  another sender, or from memory. It imports nothing of `led_protocols`.
- **The original, if it can run.** Where the license allows it and it builds on a normal
  computer, the test runs the receiver's original code. Otherwise the simulator is a
  port of it, close enough to read side by side, with the name of each function it
  follows.
- **A port is checked against its original** by recorded packets and what the original
  made of them, or by the examples in the specification. `SOURCE.md` says which.
- **It refuses what the light refuses**, with the reason: a wrong checksum, length or
  order, a packet that is too long, and a signature that is too old.
- **It keeps to the limits of the light**: how many LEDs, and how often it takes a frame.
- **Copyleft stays in the repository.** If the light's source is under the GPL, LGPL, EUPL or
  the like, add the folder and its test to `excludes` in `pyproject.toml`, and to
  `ci/test_sdist_content.py`. No other test may import them.

## A folder

| File | What is in it |
| --- | --- |
| `SOURCE.md` | A list with `Source:` (an address that holds the commit or the version), `License:`, `Covers:`, `Checked by:` and `Leaves out:` |
| `simulator.py` | A class that is a `Light` (`light.py`) |
| others | The original code with its license, and recordings |
