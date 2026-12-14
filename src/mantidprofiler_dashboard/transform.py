"""Turn finished benchmark runs' raw profiler files into run bundles, one run at a time.

A run's bundle goes to ``<profiles>/<batch_id>/<run_id>/``, the folder the dashboard joins to the
database row. Its state is read from disk only:

- done:    ``<batch_id>/<run_id>/meta.json`` exists (meta.json is written last)
- failed:  ``<batch_id>/<run_id>.failed`` exists, holding the error; not retried unless asked
- to do:   neither
"""

from __future__ import annotations

import traceback
from datetime import datetime, timezone
from pathlib import Path

from mantidprofiler_dashboard.ingest import import_run
from mantidprofiler_dashboard.io.bundle import META_FILE

FAILED_SUFFIX = ".failed"

IMPORTED, FAILED, DONE, SKIPPED_FAILED = "imported", "failed", "done", "skipped (failed before)"


def failed_file(profiles_dir: Path, batch_id: str, run_id: str) -> Path:
    return Path(profiles_dir) / batch_id / f"{run_id}{FAILED_SUFFIX}"


def pending_runs(collected: list[dict], profiles_dir: Path, retry_failed: bool = False) -> list[dict]:
    """The collected runs (rows with batch_id, run_id, profiler_directory) still to import: not done,
    and not failed before (unless ``retry_failed``). """
    profiles_dir = Path(profiles_dir)
    pending = []
    for row in collected:
        batch_id, run_id = str(row["batch_id"]), str(row["run_id"])
        if (profiles_dir / batch_id / run_id / META_FILE).exists():
            continue
        if not retry_failed and failed_file(profiles_dir, batch_id, run_id).exists():
            continue
        pending.append({**row, "batch_id": batch_id, "run_id": run_id})
    return pending


def transform_run(
    raw_dir: Path, profiles_dir: Path, batch_id: str, run_id: str, retry_failed: bool = False
) -> str:
    """Import one run's raw files unless it is done, or failed before (``retry_failed`` tries again).
    Returns what happened: IMPORTED, FAILED, DONE or SKIPPED_FAILED. Never raises for a bad run, so
    one broken run cannot stop the others."""
    profiles_dir = Path(profiles_dir)
    if (profiles_dir / batch_id / run_id / META_FILE).exists():
        return DONE
    failed = failed_file(profiles_dir, batch_id, run_id)
    if failed.exists():
        if not retry_failed:
            return SKIPPED_FAILED
        failed.unlink()
    try:
        import_run(Path(raw_dir), profiles_dir, session=batch_id, run_id=run_id)
    except Exception as error:  # noqa: BLE001 - recorded for a person to read, not handled
        failed.parent.mkdir(parents=True, exist_ok=True)
        failed.write_text(
            f"{datetime.now(tz=timezone.utc).isoformat(timespec='seconds')}\n"
            f"raw files: {raw_dir}\n"
            f"{type(error).__name__}: {error}\n\n"
            f"{traceback.format_exc()}"
        )
        return FAILED
    return IMPORTED
