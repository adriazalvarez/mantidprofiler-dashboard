"""Run bundles: one folder per profiled run.

    <runs_dir>/<run_id>/
        meta.json           description of the run (see ``ingest.import_run`` for the fields)
        algorithms.parquet  record_id, thread_id, name, start, end, parent, depth
        cpu.parquet         t, cpu_percent, rss_mb, vms_mb, active_threads, total_threads
        disk.parquet        t, read_gbps, write_gbps, read_storage_gbps, write_storage_gbps
        stats.parquet       per-algorithm stats (analysis.stats), derived; rebuilt by ``reindex``
        raw/                original files, if imported with --copy-raw

All times are seconds from the run start (meta.start_epoch). cpu/disk files are absent when the run
had no such log. Bundles are self-contained: copy, share or delete them as folders.
"""

from __future__ import annotations

import json
from functools import cached_property
from pathlib import Path

import pandas as pd

BUNDLE_VERSION = 1
META_FILE = "meta.json"


def write_table(run_dir: Path, name: str, table: pd.DataFrame | None) -> None:
    if table is not None:
        table.to_parquet(run_dir / f"{name}.parquet", index=False)


def write_meta(run_dir: Path, meta: dict) -> None:
    tmp = run_dir / (META_FILE + ".tmp")
    tmp.write_text(json.dumps(meta, indent=2, sort_keys=True) + "\n")
    tmp.replace(run_dir / META_FILE)  # atomic, so a scan never sees half a file


def read_meta(run_dir: Path) -> dict:
    return json.loads((Path(run_dir) / META_FILE).read_text())


class RunBundle:
    """A stored run. Tables are read on first access and then kept."""

    def __init__(self, run_dir: Path | str):
        self.dir = Path(run_dir)
        self.meta = read_meta(self.dir)

    @property
    def run_id(self) -> str:
        return self.meta["run_id"]

    @property
    def label(self) -> str:
        return self.meta.get("label") or self.run_id

    def _table(self, name: str) -> pd.DataFrame | None:
        path = self.dir / f"{name}.parquet"
        return pd.read_parquet(path) if path.exists() else None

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
