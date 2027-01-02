"""The table of send_cost.py, and how it reads callgrind's dumps."""

import pytest

from ci.send_cost import Count, Report, counts, table


def _profile(*totals: int) -> str:
    return "\n".join(f"part: 1\nsummary: 7\n\ntotals: {total}\n" for total in totals)


def test_the_smallest_round_of_each_case_counts() -> None:
    report: Report = {
        "rounds": 3,
        "sends": 10,
        "cases": {"one": None, "gone": "TypeError: what", "two": None},
    }
    # The start, three rounds, what is between the cases, three rounds, the end.
    profile = _profile(9_999, 110, 100, 900, 8_888, 50, 70, 60, 7_777)
    assert counts(profile, report) == {
        "one": Count(10),
        "gone": Count(None, "TypeError: what"),
        "two": Count(5),
    }


def test_a_dump_too_many_is_an_error() -> None:
    report: Report = {"rounds": 1, "sends": 1, "cases": {"one": None}}
    with pytest.raises(RuntimeError, match="4 dumps for 1 cases"):
        counts(_profile(1, 2, 3, 4), report)


def test_the_largest_change_comes_first_and_only_large_ones_are_marked() -> None:
    base = {"same": 100.0, "slower": 1_000.0, "a little": 100.0, "faster": 100.0}
    head = {"same": 100.0, "slower": 1_450.0, "a little": 100.8, "faster": 90.0}
    lines = table(
        {name: Count(each) for name, each in base.items()},
        {name: Count(each) for name, each in head.items()},
    ).splitlines()
    assert [line for line in lines if line.startswith("| ")][2:] == [
        "| slower | 1,000 | 1,450 | **+45.0%, more work** |",
        "| faster | 100 | 90 | **-10.0%, less work** |",
        "| a little | 100 | 101 | +0.8% |",
        "| same | 100 | 100 | +0.0% |",
    ]
    assert "1 became more work and 1 less" in "\n".join(lines)


def test_what_one_version_cannot_run_has_no_comparison() -> None:
    text = table(
        {"old": Count(None, "TypeError: what"), "fine": Count(1)},
        {"old": Count(5), "fine": Count(1), "new": Count(7)},
    )
    assert "| old | - | 5 | no comparison |" in text
    assert "| new | - | 7 | no comparison |" in text
    assert "2 can't be compared" in text
    assert "- Before: TypeError: what\n  (old)" in text
