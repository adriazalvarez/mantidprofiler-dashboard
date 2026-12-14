"""import_run with run_id: the run folder gets exactly the database's run_id, as the transform needs."""

from __future__ import annotations

from pathlib import Path

import pytest

from mantidprofiler_dashboard.ingest import import_run
from mantidprofiler_dashboard.io.bundle import read_meta

BATCH = "1dfb560f-814e-5546-beda-589ffa606491"


def raw_run(folder: Path) -> Path:
    """The smallest raw run: a timings file with one algorithm, no CPU or disk log."""
    folder.mkdir(parents=True)
    (folder / "algotimeregister.out").write_text(
        "START_POINT: 1764600000000000000 MAX_THREAD: 4\n"
        "ThreadID=1, AlgorithmName=Load, StartTime=0, EndTime=2000000000\n"
    )
    return folder


def test_run_folder_named_by_run_id(tmp_path):
    source = raw_run(tmp_path / "inbox" / BATCH / "3")
    run_dir = import_run(source, tmp_path / "profiles", session=BATCH, run_id="3")
    assert run_dir == tmp_path / "profiles" / BATCH / "3"
    assert read_meta(run_dir)["run_id"] == "3"


def test_without_run_id_folder_named_by_time_and_label(tmp_path):
    source = raw_run(tmp_path / "inbox" / BATCH / "3")
    run_dir = import_run(source, tmp_path / "profiles", session=BATCH)
    assert run_dir.name.endswith("_3") and run_dir.name != "3"


def test_same_run_id_twice_is_refused(tmp_path):
    source = raw_run(tmp_path / "inbox" / BATCH / "3")
    import_run(source, tmp_path / "profiles", session=BATCH, run_id="3")
    with pytest.raises(FileExistsError):
        import_run(source, tmp_path / "profiles", session=BATCH, run_id="3")


def test_leftover_of_an_interrupted_import_is_replaced(tmp_path):
    source = raw_run(tmp_path / "inbox" / BATCH / "3")
    leftover = tmp_path / "profiles" / BATCH / "3"
    leftover.mkdir(parents=True)
    (leftover / "algorithms.parquet.tmp").write_text("half written")  # no meta.json: never finished
    run_dir = import_run(source, tmp_path / "profiles", session=BATCH, run_id="3")
    assert run_dir == leftover
    assert read_meta(run_dir)["run_id"] == "3"
    assert not (run_dir / "algorithms.parquet.tmp").exists()


def test_failed_import_leaves_no_finished_run(tmp_path):
    source = tmp_path / "inbox" / BATCH / "3"
    source.mkdir(parents=True)
    (source / "algotimeregister.out").write_text("not a timings file\n")
    with pytest.raises(ValueError):
        import_run(source, tmp_path / "profiles", session=BATCH, run_id="3")
    assert not (tmp_path / "profiles" / BATCH / "3" / "meta.json").exists()
