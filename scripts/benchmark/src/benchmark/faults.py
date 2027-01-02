"""Finds what makes a result worthless, so that no table shows it."""

import statistics
from collections.abc import Mapping, Sequence
from dataclasses import dataclass

from benchmark.cases import Kind

# Rounds that differ by more than this are not of the same thing.
SPREAD = 0.05


@dataclass(frozen=True)
class Speed:
    """What came of a case as fast as it goes.

    rounds: the median of each round in seconds, for each kind of time.
    expected, given: packets that the cards should have got and did, or None for TCP.
    failed: frames that the sender says it could not send.
    reconnected: how often it connected again.
    """

    rounds: Mapping[Kind, Sequence[float]]
    expected: int | None
    given: int | None
    failed: int
    reconnected: int


def differ(rounds: Sequence[float]) -> float:
    """By what part the slowest round is slower than the fastest."""
    return max(rounds) / min(rounds) - 1


def calls_differ(rounds: Sequence[Sequence[float]], spread: float = SPREAD) -> bool:
    """Whether the rounds of single calls differ too much to give a number. They may
    differ twice as much: a single call has more luck in it than the mean of many."""
    return differ([statistics.median(seconds) for seconds in rounds]) > 2 * spread


def of_speed(speed: Speed, spread: float = SPREAD) -> list[str]:
    """What is wrong with all of a case. If only the rounds of making packets differ, that
    number alone is left out."""
    found = []
    if speed.failed:
        found.append(f"it could not send {speed.failed:,} frames")
    if speed.reconnected:
        found.append(f"it connected again {speed.reconnected:,} times")
    if speed.expected != speed.given:
        found.append(f"it sent {speed.given:,} packets and not {speed.expected:,}")
    for kind, rounds in speed.rounds.items():
        if kind != "make" and (part := differ(rounds)) > spread:
            found.append(f"its rounds differ by {part:.0%} ({kind})")
    return found


def of_calls(
    expected: int | None, given: int | None, failed: int, reconnected: int
) -> list[str]:
    """What is wrong with a round of single calls at 60 frames a second."""
    found = []
    if failed:
        found.append(f"it could not send {failed:,} frames in single calls")
    if reconnected:
        found.append(f"it connected again {reconnected:,} times in single calls")
    if expected != given:
        found.append(f"it sent {given:,} packets in single calls and not {expected:,}")
    return found


def of_steady(expected: int, arrived: int, failed: int) -> list[str]:
    """What is wrong with a case at 60 frames a second over a good network."""
    found = []
    if failed:
        found.append(f"it could not send {failed:,} frames at a steady speed")
    if expected != arrived:
        found.append(
            f"{arrived:,} packets arrived at a steady speed and not {expected:,}"
        )
    return found
