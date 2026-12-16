"""summarise_repeats: one row per run set and script, the repeats averaged."""

import math

import pandas as pd
import pytest

from mantidprofiler_dashboard.analysis.compare import mean_times, summarise_repeats

COLUMNS = ["session", "runner_image", "script", "repeat_id", "handler_status", "elapsed_seconds", "duration_s"]


def catalog(*runs):
    return pd.DataFrame(runs, columns=COLUMNS)


def only_row(summary, script="a.py"):
    rows = summary[summary["script"] == script]
    assert len(rows) == 1
    return rows.iloc[0]


def test_mean_and_spread_of_the_repeats():
    row = only_row(
        summarise_repeats(
            catalog(
                ("b1", "img", "a.py", 1, "SUCCESSFUL", 10.0, None),
                ("b1", "img", "a.py", 2, "SUCCESSFUL", 11.0, None),
                ("b1", "img", "a.py", 3, "SUCCESSFUL", 12.0, None),
            )
        )
    )
    assert row["mean_s"] == pytest.approx(11.0)
    assert row["spread"] == pytest.approx(2.0 / 11.0)
    assert (row["n_ok"], row["n_failed"], row["time_source"]) == (3, 0, "elapsed_seconds")


def test_failed_repeats_are_counted_not_averaged():
    row = only_row(
        summarise_repeats(
            catalog(
                ("b1", "img", "a.py", 1, "SUCCESSFUL", 10.0, None),
                ("b1", "img", "a.py", 2, "FAILED", 99.0, None),
                ("b1", "img", "a.py", 3, "SUCCESSFUL", None, None),  # no time reported
            )
        )
    )
    assert row["mean_s"] == pytest.approx(10.0)
    assert math.isnan(row["spread"])  # one time only
    assert (row["n_ok"], row["n_failed"]) == (1, 2)


def test_one_row_per_batch_image_and_script():
    summary = summarise_repeats(
        catalog(
            ("b1", "img1", "a.py", 1, "SUCCESSFUL", 1.0, None),
            ("b1", "img2", "a.py", 1, "SUCCESSFUL", 2.0, None),
            ("b1", "img1", "b.py", 1, "SUCCESSFUL", 3.0, None),
            ("b2", "img1", "a.py", 1, "SUCCESSFUL", 4.0, None),
        )
    )
    assert list(zip(summary["session"], summary["runner_image"], summary["script"], summary["mean_s"])) == [
        ("b1", "img1", "a.py", 1.0),
        ("b1", "img2", "a.py", 2.0),
        ("b1", "img1", "b.py", 3.0),
        ("b2", "img1", "a.py", 4.0),
    ]


def test_without_a_database_the_profile_duration_is_used():
    row = only_row(
        summarise_repeats(
            catalog(
                ("b1", None, "a.py", None, None, None, 5.0),
                ("b1", None, "a.py", None, None, None, 7.0),
            )
        )
    )
    assert row["runner_image"] == ""
    assert row["mean_s"] == pytest.approx(6.0)
    assert (row["n_ok"], row["time_source"]) == (2, "duration_s")


def test_elapsed_and_duration_are_never_averaged_together():
    row = only_row(
        summarise_repeats(
            catalog(
                ("b1", "img", "a.py", 1, "SUCCESSFUL", 10.0, 13.0),
                ("b1", "img", "a.py", 2, "SUCCESSFUL", None, 12.0),  # no elapsed time: failed
            )
        )
    )
    assert row["mean_s"] == pytest.approx(10.0)
    assert (row["n_ok"], row["n_failed"], row["time_source"]) == (1, 1, "elapsed_seconds")


def test_no_time_at_all():
    row = only_row(summarise_repeats(catalog(("b1", "img", "a.py", 1, "FAILED", None, None))))
    assert math.isnan(row["mean_s"])
    assert (row["n_ok"], row["n_failed"], row["time_source"]) == (0, 1, None)


def test_empty_catalog():
    assert summarise_repeats(catalog()).empty


def test_mean_times_one_column_per_run_set_in_the_order_given():
    summary = summarise_repeats(
        catalog(
            ("b1", "img", "a.py", 1, "SUCCESSFUL", 10.0, None),
            ("b1", "img", "b.py", 1, "SUCCESSFUL", 20.0, None),
            ("b2", "img", "a.py", 1, "SUCCESSFUL", 12.0, None),
            ("b3", "img", "a.py", 1, "SUCCESSFUL", 99.0, None),  # not asked for
        )
    )
    table = mean_times(summary, [("b2", "img"), ("b1", "img"), ("b9", "img")])
    assert list(table.index) == ["a.py", "b.py"]
    assert list(table.columns) == [0, 1, 2]
    assert table.loc["a.py", 0] == pytest.approx(12.0)
    assert table.loc["a.py", 1] == pytest.approx(10.0)
    assert math.isnan(table.loc["b.py", 0])  # b2 has no b.py
    assert table[2].isna().all()  # b9 has no runs


def test_mean_times_of_nothing():
    table = mean_times(summarise_repeats(catalog()), [("b1", "img")])
    assert table.empty
    assert list(table.columns) == [0]
