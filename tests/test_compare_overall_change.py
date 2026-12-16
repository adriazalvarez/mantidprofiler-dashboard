"""ratios_to_baseline and overall_change: each run set's times against the baseline's."""

import math

import pandas as pd
import pytest

from mantidprofiler_dashboard.analysis.compare import TIME_COLUMNS, overall_change, ratios_to_baseline

BASE = ("b1", "img")
NEW = ("b2", "img")


def times(*rows):
    """(session, image, script, time_s, time_source) rows; fastest and slowest repeat both time_s."""
    return pd.DataFrame([(*row[:4], row[3], row[3], row[4]) for row in rows], columns=TIME_COLUMNS)


TIMES = times(
    ("b1", "img", "a.py", 10.0, "elapsed_seconds"),
    ("b1", "img", "b.py", 20.0, "elapsed_seconds"),
    ("b2", "img", "a.py", 5.0, "elapsed_seconds"),
    ("b2", "img", "b.py", 40.0, "elapsed_seconds"),
    ("b2", "img", "c.py", 1.0, "elapsed_seconds"),  # not in the baseline
)


def test_ratio_to_the_baseline_time_of_the_same_script():
    ratios = ratios_to_baseline(TIMES, BASE)
    new = ratios[ratios["session"] == "b2"]
    assert dict(zip(new["script"], new["ratio"])) == {"a.py": 0.5, "b.py": 2.0}


def test_repeats_against_the_baseline_mean():
    ratios = ratios_to_baseline(
        times(
            ("b1", "img", "a.py", 9.0, "elapsed_seconds"),
            ("b1", "img", "a.py", 11.0, "elapsed_seconds"),
            ("b2", "img", "a.py", 12.0, "elapsed_seconds"),
        ),
        BASE,
    )
    assert list(ratios["ratio"]) == pytest.approx([0.9, 1.1, 1.2])


def test_a_different_time_source_is_not_compared():
    ratios = ratios_to_baseline(
        times(
            ("b1", "img", "a.py", 10.0, "elapsed_seconds"),
            ("b2", "img", "a.py", 12.0, "duration_s"),
        ),
        BASE,
    )
    assert list(ratios["session"]) == ["b1"]


def test_overall_change_is_the_geometric_mean_of_the_ratios():
    change = overall_change(ratios_to_baseline(TIMES, BASE), [BASE, NEW])
    assert list(change["change"]) == pytest.approx([0.0, 0.0])  # 0.5 and 2.0 cancel out
    assert list(change["n_scripts"]) == [2, 2]


def test_overall_change_without_ratios():
    change = overall_change(ratios_to_baseline(TIMES, BASE), [("b3", "img")])
    assert math.isnan(change["change"].iloc[0])
    assert change["n_values"].iloc[0] == 0


def test_fastest_and_slowest_repeats_as_ratios():
    ratios = ratios_to_baseline(
        pd.DataFrame(
            [
                ("b1", "img", "a.py", 10.0, 9.0, 11.0, "duration_s"),
                ("b2", "img", "a.py", 12.0, 11.0, 14.0, "duration_s"),
            ],
            columns=TIME_COLUMNS,
        ),
        BASE,
    )
    new = ratios[ratios["session"] == "b2"].iloc[0]
    assert (new["ratio"], new["ratio_min"], new["ratio_max"]) == pytest.approx((1.2, 1.1, 1.4))
