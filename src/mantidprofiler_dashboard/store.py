"""Access to a folder of run bundles, and selections of runs for the figures."""

from __future__ import annotations

from dataclasses import dataclass, field
from functools import cached_property
from pathlib import Path

import pandas as pd

from mantidprofiler_dashboard.analysis.stats import derive, merge_stats
from mantidprofiler_dashboard.io.bundle import META_FILE, RunBundle

# catalog columns, in display order
CATALOG_COLUMNS = [
    "run_id",
    "label",
    "script",
    "tags",
    "start_utc",
    "duration_s",
    "nthreads",
    "n_records",
    "n_algorithms",
    "fill_factor",
    "host",
    "mantid_version",
    "has_cpu",
    "has_disk",
    "warnings",
]


class RunStore:
    """Runs in ``root``. Bundles are cached and reloaded only when their meta.json changes."""

    def __init__(self, root: Path | str):
        self.root = Path(root)
        self._runs: dict[str, tuple[float, RunBundle]] = {}

    def _meta_paths(self) -> list[Path]:
        return sorted(self.root.glob(f"*/{META_FILE}"))

    def run(self, run_id: str) -> RunBundle:
        meta_path = self.root / run_id / META_FILE
        mtime = meta_path.stat().st_mtime
        cached = self._runs.get(run_id)
        if cached is None or cached[0] != mtime:
            cached = (mtime, RunBundle(meta_path.parent))
            self._runs[run_id] = cached
        return cached[1]

    def catalog(self) -> pd.DataFrame:
        """One row per run, from meta.json files only (no tables are read)."""
        rows = []
        for meta_path in self._meta_paths():
            meta = self.run(meta_path.parent.name).meta
            row = {column: meta.get(column) for column in CATALOG_COLUMNS}
            row["tags"] = ", ".join(meta.get("tags") or [])
            row["warnings"] = " | ".join(meta.get("warnings") or [])
            if meta.get("cpu_core_s") is not None and meta.get("capacity_core_s"):
                row["fill_factor"] = meta["cpu_core_s"] / meta["capacity_core_s"]
            rows.append(row)
        return pd.DataFrame(rows, columns=CATALOG_COLUMNS)


@dataclass
class Selection:
    """The runs a figure is built from."""

    store: RunStore
    run_ids: list[str] = field(default_factory=list)

    @cached_property
    def runs(self) -> list[RunBundle]:
        return [self.store.run(run_id) for run_id in self.run_ids]

    def __len__(self) -> int:
        return len(self.run_ids)

    @cached_property
    def stats(self) -> pd.DataFrame:
        """Per-run stats stacked, with run_id and label columns."""
        frames = [run.stats.assign(run_id=run.run_id, label=run.label) for run in self.runs if not run.stats.empty]
        return pd.concat(frames, ignore_index=True) if frames else pd.DataFrame()

    @cached_property
    def merged(self) -> pd.DataFrame:
        """One row per algorithm over all selected runs, with derived ratios."""
        return derive(merge_stats(self.stats)) if not self.stats.empty else pd.DataFrame()

    @cached_property
    def fill_factor(self) -> float | None:
        """CPU use of the whole selection as a fraction of the cores available to it."""
        used = [r.meta.get("cpu_core_s") for r in self.runs]
        capacity = [r.meta.get("capacity_core_s") for r in self.runs]
        pairs = [(u, c) for u, c in zip(used, capacity) if u is not None and c]
        return sum(u for u, _ in pairs) / sum(c for _, c in pairs) if pairs else None
