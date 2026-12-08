"""RunStore with a database: which sessions and runs exist, and how rows are joined to folders.

A fake catalog stands in for Postgres: it returns the DataFrames DatabaseCatalog would.
"""

from __future__ import annotations

import json
from datetime import datetime, timezone

import pandas as pd
import pytest

from mantidprofiler_dashboard.catalog_db import DatabaseCatalog, DatabaseSettings
from mantidprofiler_dashboard.store import RunStore, short_image

BATCH = "1dfb560f-814e-5546-beda-589ffa606491"
IMAGE_A = "sample.local/mantid:A"
CREATED = datetime(2026, 12, 1, 16, 44, 19, tzinfo=timezone.utc)


class FakeCatalog(DatabaseCatalog):
    def __init__(self, batches: pd.DataFrame, runs: pd.DataFrame):
        super().__init__(DatabaseSettings(dbname="fake"))
        self._batches, self._runs = batches, runs

    def batches(self) -> pd.DataFrame:
        return self._batches

    def runs(self, batch_id: str) -> pd.DataFrame:
        return self._runs[self._runs["batch_id"] == batch_id].reset_index(drop=True)


def run_row(run_id: int, script: str = "dummy_script", status: str = "SUCCESSFUL", repeat_id: int = 1) -> dict:
    return {
        "batch_id": BATCH,
        "run_id": run_id,
        "repeat_id": repeat_id,
        "script_path": f"src/benchmarking/scripts/Sample/{script}.py",
        "runner_image": IMAGE_A,
        "handler_status": status,
        "status_message": "done" if status == "SUCCESSFUL" else "the script raised",
        "elapsed_seconds": 9.2 if status == "SUCCESSFUL" else float("nan"),
    }


@pytest.fixture
def store(tmp_path):
    """Folders for runs 1, 2 and 3; database rows for runs 1, 2 and 4 (4 failed, so it has no folder)."""
    for run_id in (1, 2, 3):
        run_dir = tmp_path / BATCH / str(run_id)
        run_dir.mkdir(parents=True)
        (run_dir / "meta.json").write_text(json.dumps({"label": f"folder {run_id}", "duration_s": 10.0 + run_id}))
    batches = pd.DataFrame(
        [
            {
                "batch_id": BATCH,
                "created_at": CREATED,
                "n_runs": 3,
                "n_failed": 1,
                "event": "push",
                "commit_sha": "232db35f0000000000000000000000000000abcd",
                "repository": "sample.local/enterprise",
            }
        ]
    )
    runs = pd.DataFrame([run_row(1), run_row(2, repeat_id=2), run_row(4, script="failing_script", status="FAILED")])
    return RunStore(tmp_path, FakeCatalog(batches, runs))


def test_sessions_are_the_database_batches(store):
    [session] = store.sessions()
    assert session["session_id"] == BATCH
    assert session["label"] == "push · 232db35"
    assert (session["n_runs"], session["n_failed"]) == (3, 1)
    assert session["created_utc"] == "2026-12-01T16:44:19+00:00"


def test_rows_joined_to_folders(store):
    catalog = store.catalog(BATCH).set_index("run_id")
    # the database decides what exists: folder 3 has no row, so it is left out; row 4 has no folder
    assert list(catalog.index) == ["1", "2", "4"]
    assert list(catalog["has_profile"]) == [True, True, False]
    assert list(catalog["key"]) == [f"{BATCH}/1", f"{BATCH}/2", f"{BATCH}/4"]
    # meta.json values come through where there is a folder, and are missing where there isn't
    assert catalog.loc["1", "duration_s"] == 11.0
    assert pd.isna(catalog.loc["4", "duration_s"])


def test_runs_named_from_the_database(store):
    catalog = store.catalog(BATCH).set_index("run_id")
    assert catalog.loc["2", "label"] == "dummy_script · mantid:A · repeat 2"
    assert catalog.loc["2", "group"] == "dummy_script · mantid:A"
    assert catalog.loc["4", "label"] == "failing_script · mantid:A · repeat 1"
    assert catalog.loc["4", "handler_status"] == "FAILED"


def test_files_only_mode_unchanged(store):
    files_only = RunStore(store.root).catalog(BATCH)
    assert list(files_only["run_id"].isna()) == [True, True, True]  # sample meta.json files have no run_id
    assert list(files_only["label"]) == ["folder 1", "folder 2", "folder 3"]
    assert files_only["has_profile"].all()


@pytest.mark.parametrize(
    ("image", "short"),
    [
        (
            "ghcr.io/fiaisis/mantid@sha256:7bf359f7996be5cb879e586f63c7c49b62dce6015e8a30b198810406d636ca22",
            "mantid@7bf359f",
        ),
        ("sample.local/mantid:A", "mantid:A"),
        ("ghcr.io/owner/mantid:7.0.0", "mantid:7.0.0"),
        ("mantid", "mantid"),
        ("", ""),
        (None, ""),
    ],
)
def test_short_image(image, short):
    assert short_image(image) == short
