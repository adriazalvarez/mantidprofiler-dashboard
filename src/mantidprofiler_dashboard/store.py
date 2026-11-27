"""Access to a folder of run bundles, and selections of runs for the figures."""

from __future__ import annotations

from dataclasses import dataclass, field
from functools import cached_property
from pathlib import Path

import pandas as pd

from mantidprofiler_dashboard.analysis.stats import compute_stats, cpu_in_window, crop, derive, merge_stats
from mantidprofiler_dashboard.io.bundle import META_FILE, RunBundle

# A time window in seconds from each run's start: (start, end), None = no limit on that side.
Window = tuple[float | None, float | None]
NO_WINDOW: Window = (None, None)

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

    WINDOW_CACHE_SIZE = 2000  # windowed stats tables kept, one per run and window

    def __init__(self, root: Path | str):
        self.root = Path(root)
        self._runs: dict[str, tuple[float, RunBundle]] = {}
        self._window_stats: dict[tuple, pd.DataFrame] = {}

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

    def stats(self, run: RunBundle, window: Window) -> pd.DataFrame:
        """A run's per-algorithm stats over ``window``: the stored stats when there is no window,
        else computed from the run's tables and kept for the next figure."""
        if window == NO_WINDOW:
            return run.stats
        key = (run.run_id, id(run), window)  # id(run) changes when the bundle is reloaded
        if key not in self._window_stats:
            if len(self._window_stats) >= self.WINDOW_CACHE_SIZE:
                self._window_stats.clear()
            algorithms = crop(run.algorithms, *window) if not run.algorithms.empty else run.algorithms
            self._window_stats[key] = compute_stats(algorithms, run.cpu, run.disk, int(run.meta["nthreads"]))
        return self._window_stats[key]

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
    """The runs a figure is built from, and the time window within each run that counts."""

    store: RunStore
    run_ids: list[str] = field(default_factory=list)
    window: Window = NO_WINDOW

    @cached_property
    def runs(self) -> list[RunBundle]:
        return [self.store.run(run_id) for run_id in self.run_ids]

    def __len__(self) -> int:
        return len(self.run_ids)

    @cached_property
    def stats(self) -> pd.DataFrame:
        """Per-run stats over the window, stacked, with run_id and label columns."""
        tables = [(run, self.store.stats(run, self.window)) for run in self.runs]
        frames = [stats.assign(run_id=run.run_id, label=run.label) for run, stats in tables if not stats.empty]
        return pd.concat(frames, ignore_index=True) if frames else pd.DataFrame()

    @cached_property
    def merged(self) -> pd.DataFrame:
        """One row per algorithm over all selected runs, with derived ratios."""
        return derive(merge_stats(self.stats)) if not self.stats.empty else pd.DataFrame()

    @cached_property
    def fill_factor(self) -> float | None:
        """CPU use of the selection (over the window) as a fraction of the cores available to it."""
        totals: list[tuple[float | None, float | None]]
        if self.window == NO_WINDOW:
            totals = [(r.meta.get("cpu_core_s"), r.meta.get("capacity_core_s")) for r in self.runs]
        else:
            totals = [cpu_in_window(r.cpu, int(r.meta["nthreads"]), *self.window) or (None, None) for r in self.runs]
        pairs = [(u, c) for u, c in totals if u is not None and c]
        return sum(u for u, _ in pairs) / sum(c for _, c in pairs) if pairs else None
