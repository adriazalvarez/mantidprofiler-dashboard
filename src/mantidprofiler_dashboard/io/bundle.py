"""Sessions and run bundles.

A session is a set of runs recorded together: one ``profile_runs.py`` batch today, one benchmark
batch on a Mantid image later. Every run belongs to exactly one session.

    <runs_dir>/<session_id>/
        session.json        description of the session (see ``ingest.ensure_session`` for the fields)
        <run_id>/           one run bundle per profiled run

    <runs_dir>/<session_id>/<run_id>/
        meta.json           description of the run (see ``ingest.import_run`` for the fields)
        algorithms.parquet  record_id, thread_id, name, start, end, parent, depth
        cpu.parquet         t, cpu_percent, rss_mb, vms_mb, active_threads, total_threads
        disk.parquet        t, read_gbps, write_gbps, read_storage_gbps, write_storage_gbps
        stats.parquet       per-algorithm stats (analysis.stats), derived; rebuilt by ``reindex``
        raw/                original files, if imported with --copy-raw

All times are seconds from the run start (meta.start_epoch). cpu/disk files are absent when the run
had no such log. Bundles are self-contained: copy, share or delete them as folders. A run is known
by its key, ``<session_id>/<run_id>``, its folder relative to the runs folder.
"""

from __future__ import annotations

import json
from functools import cached_property
from pathlib import Path

import pandas as pd

BUNDLE_VERSION = 1
META_FILE = "meta.json"
SESSION_FILE = "session.json"


def write_table(run_dir: Path, name: str, table: pd.DataFrame | None) -> None:
    if table is not None:
        tmp = run_dir / f"{name}.parquet.tmp"
        table.to_parquet(tmp, index=False)
        tmp.replace(run_dir / f"{name}.parquet")  # atomic, so the dashboard never reads half a file


def write_json(path: Path, data: dict) -> None:
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(data, indent=2, sort_keys=True) + "\n")
    tmp.replace(path)  # atomic, so a scan never sees half a file


def write_meta(run_dir: Path, meta: dict) -> None:
    write_json(run_dir / META_FILE, meta)


def read_meta(run_dir: Path) -> dict:
    return json.loads((Path(run_dir) / META_FILE).read_text())


def write_session(session_dir: Path, session: dict) -> None:
    write_json(session_dir / SESSION_FILE, session)


def read_session(session_dir: Path) -> dict:
    return json.loads((Path(session_dir) / SESSION_FILE).read_text())


class RunBundle:
    """A stored run. Tables are read on first access and then kept."""

    def __init__(self, run_dir: Path | str):
        self.dir = Path(run_dir)
        self.meta = read_meta(self.dir)

    @property
    def run_id(self) -> str:
        return self.meta["run_id"]

    @property
    def session_id(self) -> str:
        return self.dir.parent.name

    @property
    def key(self) -> str:
        """``<session_id>/<run_id>``: unique in a runs folder, even if a run is imported twice."""
        return f"{self.session_id}/{self.dir.name}"

    @property
    def label(self) -> str:
        return self.meta.get("label") or self.run_id

    def _table(self, name: str) -> pd.DataFrame | None:
        path = self.dir / f"{name}.parquet"
        return pd.read_parquet(path) if path.exists() else None

    # Every run has algorithms and stats, so a missing table is empty. cpu and disk are None when the
    # run had no such log, which the figures check for.

    @cached_property
    def algorithms(self) -> pd.DataFrame:
        table = self._table("algorithms")
        return table if table is not None else pd.DataFrame()

    @cached_property
    def cpu(self) -> pd.DataFrame | None:
        return self._table("cpu")

    @cached_property
    def disk(self) -> pd.DataFrame | None:
        return self._table("disk")

    @cached_property
    def stats(self) -> pd.DataFrame:
        table = self._table("stats")
        return table if table is not None else pd.DataFrame()
