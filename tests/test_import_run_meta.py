"""run_meta.json: the CPU count and disk unit it records are used, unless given as arguments.

Two writers: profile_runs.py writes ``nthreads``; mantidprofiler's run mode writes ``cpus`` and
``disk_unit`` ("Gb/s", or "GB/s" when recorded with --bytes).
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from mantidprofiler_dashboard.ingest import import_run
from mantidprofiler_dashboard.io.bundle import read_meta

START_S = 1764600000  # epoch seconds


def raw_run(folder: Path, run_meta: dict | None = None) -> Path:
    """A tiny raw run: one algorithm on a header claiming 2 threads, and a disk log."""
    folder.mkdir(parents=True)
    (folder / "algotimeregister.out").write_text(
        f"START_POINT: {START_S * 10**9} MAX_THREAD: 2\n"
        "ThreadID=1, AlgorithmName=Load, StartTime=0, EndTime=2000000000\n"
    )
    (folder / "mantiddisk.txt").write_text(
        f"START_TIME: {START_S}\n{START_S + 1} 8.0 0.0 0.0 0.0\n{START_S + 2} 8.0 0.0 0.0 0.0\n"
    )
    if run_meta is not None:
        (folder / "run_meta.json").write_text(json.dumps(run_meta))
    return folder


def imported_meta(tmp_path: Path, run_meta: dict | None = None, **arguments) -> dict:
    source = raw_run(tmp_path / "raw", run_meta)
    return read_meta(import_run(source, tmp_path / "profiles", session="batch", run_id="1", **arguments))


def test_run_mode_keys_are_used(tmp_path):
    meta = imported_meta(tmp_path, {"cpus": 14, "disk_unit": "GB/s"})
    assert meta["nthreads"] == 14
    assert meta["raw_disk_unit"] == "GBps"


def test_run_mode_bits_per_second(tmp_path):
    assert imported_meta(tmp_path, {"disk_unit": "Gb/s"})["raw_disk_unit"] == "Gbps"


def test_profile_runs_key_still_used(tmp_path):
    assert imported_meta(tmp_path, {"nthreads": 8})["nthreads"] == 8


def test_arguments_win_over_run_meta(tmp_path):
    meta = imported_meta(tmp_path, {"cpus": 14, "disk_unit": "GB/s"}, nthreads=4, disk_unit="Gbps")
    assert meta["nthreads"] == 4
    assert meta["raw_disk_unit"] == "Gbps"


def test_defaults_without_run_meta(tmp_path):
    meta = imported_meta(tmp_path)
    assert meta["nthreads"] == 2  # MAX_THREAD from the timings header
    assert meta["raw_disk_unit"] == "Gbps"


def test_unknown_disk_unit_refused(tmp_path):
    with pytest.raises(ValueError, match="disk_unit"):
        imported_meta(tmp_path, {"disk_unit": "MB/s"})
