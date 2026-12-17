"""Peak memory: stored in meta.json at import and by reindex, and compared against the baseline."""

from __future__ import annotations

import math
from pathlib import Path

import pandas as pd

from mantidprofiler_dashboard.analysis.compare import peak_memory
from mantidprofiler_dashboard.ingest import import_run, reindex
from mantidprofiler_dashboard.io.bundle import read_meta, write_meta

START_S = 1764600000  # epoch seconds


def raw_run(folder: Path) -> Path:
    """A tiny raw run: one algorithm, and a CPU log whose memory peaks at 300 MB."""
    folder.mkdir(parents=True)
    (folder / "algotimeregister.out").write_text(
        f"START_POINT: {START_S * 10**9} MAX_THREAD: 2\n"
        "ThreadID=1, AlgorithmName=Load, StartTime=0, EndTime=2000000000\n"
    )
    (folder / "mantidprofile.txt").write_text(
        f"START_TIME: {START_S}\n"
        f"{START_S + 0.5} 100.0 120.0 400.0 [pthread(id=1, user_time=0.1, system_time=0.0)]\n"
        f"{START_S + 1.0} 100.0 300.0 500.0 [pthread(id=1, user_time=0.6, system_time=0.0)]\n"
        f"{START_S + 1.5} 100.0 200.0 500.0 [pthread(id=1, user_time=1.1, system_time=0.0)]\n"
    )
    return folder


def test_import_stores_the_peak(tmp_path):
    run_dir = import_run(raw_run(tmp_path / "raw"), tmp_path / "runs", session="batch", run_id="1", nthreads=2)
    assert read_meta(run_dir)["peak_rss_mb"] == 300.0


def test_reindex_adds_the_peak_to_older_runs(tmp_path):
    run_dir = import_run(raw_run(tmp_path / "raw"), tmp_path / "runs", session="batch", run_id="1", nthreads=2)
    meta = read_meta(run_dir)
    del meta["peak_rss_mb"]
    write_meta(run_dir, dict(meta, analysis_version=2))
    assert reindex(tmp_path / "runs") == ["batch/1"]
    assert read_meta(run_dir)["peak_rss_mb"] == 300.0


COLUMNS = ["session", "runner_image", "script", "handler_status", "elapsed_seconds", "duration_s", "peak_rss_mb"]


def test_peaks_against_the_baseline():
    catalog = pd.DataFrame(
        [
            ("b1", "img", "a.py", None, None, 10.0, 1000.0),
            ("b2", "img", "a.py", None, None, 10.0, 1100.0),
            ("b2", "img", "a.py", None, None, 10.0, 1300.0),  # repeats: their mean counts
            ("b2", "img", "a.py", "FAILED", None, None, 9999.0),  # failed: left out
            ("b2", "img", "b.py", None, None, 10.0, 500.0),  # not in the baseline
            ("b2", "img", "c.py", None, 5.0, None, None),  # no profile: no peak
        ],
        columns=COLUMNS,
    )
    peaks = peak_memory(catalog, ("b1", "img")).set_index(["session", "script"])
    assert peaks.loc[("b2", "a.py"), ["peak_mb", "min_mb", "max_mb", "n_runs"]].tolist() == [1200.0, 1100.0, 1300.0, 2]
    assert math.isclose(peaks.loc[("b2", "a.py"), "change"], 0.2)
    assert math.isnan(peaks.loc[("b2", "b.py"), "change"])
    assert ("b2", "c.py") not in peaks.index


def test_figure_in_gb_with_the_repeat_range():
    from mantidprofiler_dashboard.figures.compare import peak_memory_figure

    peaks = pd.DataFrame(
        [("b1", "img", "a.py", 1024.0, 1024.0, 1024.0, 1, 0.0), ("b2", "img", "a.py", 2048.0, 1536.0, 2560.0, 2, 1.0)],
        columns=["session", "runner_image", "script", "peak_mb", "min_mb", "max_mb", "n_runs", "change"],
    )
    fig = peak_memory_figure(peaks, [("b1", "img"), ("b2", "img")], ["old", "new"], 0)
    (trace,) = fig.data
    assert list(trace.y) == [1.0, 2.0]
    assert list(trace.error_y.array) == [0.0, 0.5]
    assert trace.text[1].endswith("2.00 GB (2 runs, repeats 1.50-2.50 GB): 100.0% more")
