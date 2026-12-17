"""totals: summed time and CPU work of each run set against the baseline's, over the same scripts."""

import pandas as pd

from mantidprofiler_dashboard.analysis.compare import totals

BASE = ("b1", "img")
NEW = ("b2", "img")


CATALOG_COLUMNS = ["session", "runner_image", "script", "handler_status", "elapsed_seconds", "duration_s", "cpu_core_s"]


def catalog(*runs):
    return pd.DataFrame(runs, columns=CATALOG_COLUMNS)


def test_totals_over_the_scripts_shared_with_the_baseline():
    result = totals(
        catalog(
            ("b1", "img", "a.py", None, 10.0, 12.0, 40.0),
            ("b1", "img", "b.py", None, 20.0, 22.0, None),  # no profile: in the times only
            ("b2", "img", "a.py", None, 8.0, 10.0, 30.0),
            ("b2", "img", "a.py", None, 12.0, 14.0, 50.0),  # repeats: their mean counts
            ("b2", "img", "b.py", None, 18.0, 20.0, 60.0),
            ("b2", "img", "c.py", None, 99.0, 99.0, 99.0),  # not in the baseline
        ),
        [NEW],
        BASE,
    )
    row = result.iloc[0]
    assert (row["n_time_scripts"], row["time_s"], row["baseline_time_s"]) == (2, 32.0, 34.0)  # durations
    assert (row["n_cpu_scripts"], row["cpu_core_s"], row["baseline_cpu_core_s"]) == (1, 40.0, 40.0)


def test_totals_of_an_empty_catalog():
    result = totals(catalog(), [NEW], BASE)
    assert result[["n_time_scripts", "n_cpu_scripts"]].values.tolist() == [[0, 0]]
