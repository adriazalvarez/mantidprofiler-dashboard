"""transform_run: one run's raw files into its bundle, with failures recorded and not retried."""

from __future__ import annotations

from pathlib import Path

from mantidprofiler_dashboard.io.bundle import read_meta
from mantidprofiler_dashboard.transform import (
    DONE,
    FAILED,
    IMPORTED,
    SKIPPED_FAILED,
    failed_file,
    pending_runs,
    transform_run,
)

BATCH = "1dfb560f-814e-5546-beda-589ffa606491"
TIMINGS = "START_POINT: 1764600000000000000 MAX_THREAD: 4\nThreadID=1, AlgorithmName=Load, StartTime=0, EndTime=2000000000\n"


def raw_run(folder: Path, timings: str = TIMINGS) -> Path:
    folder.mkdir(parents=True)
    (folder / "algotimeregister.out").write_text(timings)
    return folder


def test_imports_then_done(tmp_path):
    raw, profiles = raw_run(tmp_path / "raw"), tmp_path / "profiles"
    assert transform_run(raw, profiles, BATCH, "3") == IMPORTED
    assert read_meta(profiles / BATCH / "3")["run_id"] == "3"
    assert transform_run(raw, profiles, BATCH, "3") == DONE


def test_failure_recorded_and_not_retried(tmp_path):
    raw, profiles = raw_run(tmp_path / "raw", "not a timings file\n"), tmp_path / "profiles"
    assert transform_run(raw, profiles, BATCH, "3") == FAILED
    failed = failed_file(profiles, BATCH, "3")
    assert "no START_POINT header" in failed.read_text()
    assert transform_run(raw, profiles, BATCH, "3") == SKIPPED_FAILED


def test_missing_raw_folder_is_a_failure(tmp_path):
    assert transform_run(tmp_path / "no-such-folder", tmp_path / "profiles", BATCH, "3") == FAILED


def test_retry_after_fixing_the_raw_files(tmp_path):
    raw, profiles = raw_run(tmp_path / "raw", "not a timings file\n"), tmp_path / "profiles"
    transform_run(raw, profiles, BATCH, "3")
    (raw / "algotimeregister.out").write_text(TIMINGS)
    assert transform_run(raw, profiles, BATCH, "3") == SKIPPED_FAILED
    assert transform_run(raw, profiles, BATCH, "3", retry_failed=True) == IMPORTED
    assert not failed_file(profiles, BATCH, "3").exists()


def test_pending_leaves_out_done_and_failed_runs(tmp_path):
    good, bad, profiles = raw_run(tmp_path / "good"), raw_run(tmp_path / "bad", "broken\n"), tmp_path / "profiles"
    transform_run(good, profiles, BATCH, "1")  # done
    transform_run(bad, profiles, BATCH, "2")  # failed
    collected = [
        {"batch_id": BATCH, "run_id": 1, "profiler_directory": str(good)},
        {"batch_id": BATCH, "run_id": 2, "profiler_directory": str(bad)},
        {"batch_id": BATCH, "run_id": 3, "profiler_directory": str(good)},
    ]
    pending = pending_runs(collected, profiles)
    assert [(run["batch_id"], run["run_id"]) for run in pending] == [(BATCH, "3")]  # run_id as the folder name


def test_pending_includes_failed_runs_when_retrying(tmp_path):
    bad, profiles = raw_run(tmp_path / "bad", "broken\n"), tmp_path / "profiles"
    transform_run(bad, profiles, BATCH, "2")
    collected = [{"batch_id": BATCH, "run_id": 2, "profiler_directory": str(bad)}]
    assert pending_runs(collected, profiles) == []
    assert [run["run_id"] for run in pending_runs(collected, profiles, retry_failed=True)] == ["2"]
