"""script_times: the repeats' mean per run set and script, or every repeat on its own."""

import pandas as pd
import pytest

from mantidprofiler_dashboard.analysis.compare import TIME_COLUMNS, script_times

COLUMNS = ["session", "runner_image", "script", "repeat_id", "handler_status", "elapsed_seconds", "duration_s"]

RUNS = [
    ("b1", "img", "a.py", 1, "SUCCESSFUL", 10.0, 15.0),
    ("b1", "img", "a.py", 2, "SUCCESSFUL", 14.0, 19.0),
    ("b1", "img", "a.py", 3, "FAILED", 99.0, 99.0),
    ("b2", "img", "a.py", 1, "SUCCESSFUL", 8.0, 12.0),
    ("b2", "img", "b.py", 1, "FAILED", None, None),
]


def catalog(*runs):
    return pd.DataFrame(runs, columns=COLUMNS)


def test_averaged_one_row_per_run_set_and_script():
    times = script_times(catalog(*RUNS), average=True)
    assert list(times.columns) == TIME_COLUMNS
    assert list(zip(times["session"], times["script"])) == [("b1", "a.py"), ("b2", "a.py")]  # b.py has no time
    assert list(times["time_s"]) == pytest.approx([17.0, 12.0])  # the profile durations
    assert list(times["min_s"]) == pytest.approx([15.0, 12.0])  # the fastest and slowest repeat
    assert list(times["max_s"]) == pytest.approx([19.0, 12.0])


def test_not_averaged_one_row_per_successful_repeat():
    times = script_times(catalog(*RUNS), average=False)
    assert list(times.columns) == TIME_COLUMNS
    assert list(zip(times["session"], times["time_s"])) == [("b1", 15.0), ("b1", 19.0), ("b2", 12.0)]
    assert set(times["time_source"]) == {"duration_s"}


def test_repeats_use_one_source_per_script():
    times = script_times(
        catalog(
            ("b1", "img", "a.py", 1, None, 10.0, 15.0),
            ("b1", "img", "a.py", 2, None, 12.0, None),  # no profile: left out, not mixed in
        ),
        average=False,
    )
    assert list(times["time_s"]) == [15.0]


@pytest.mark.parametrize("average", [True, False])
def test_empty_catalog(average):
    times = script_times(catalog(), average=average)
    assert times.empty
    assert list(times.columns) == TIME_COLUMNS
