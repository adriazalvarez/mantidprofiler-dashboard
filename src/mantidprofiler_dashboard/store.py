"""Access to a folder of sessions of run bundles, and selections of runs for the figures."""

from __future__ import annotations

from dataclasses import dataclass, field
from functools import cached_property
from pathlib import Path

import pandas as pd

from mantidprofiler_dashboard.analysis.stats import compute_stats, cpu_in_window, crop, derive, merge_stats
from mantidprofiler_dashboard.io.bundle import META_FILE, SESSION_FILE, RunBundle, read_session

# A time window in seconds from each run's start: (start, end), None = no limit on that side.
Window = tuple[float | None, float | None]
NO_WINDOW: Window = (None, None)

# catalog columns, in display order
CATALOG_COLUMNS = [
    "key",
    "session",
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
    """Sessions of runs in ``root`` (``<root>/<session>/<run>/``). Bundles are cached and reloaded
    only when their meta.json changes. A run is addressed by its key, ``<session>/<run_id>``."""

    WINDOW_CACHE_SIZE = 2000  # windowed stats tables kept, one per run and window

    def __init__(self, root: Path | str):
        self.root = Path(root)
        self._runs: dict[str, tuple[float, RunBundle]] = {}
        self._window_stats: dict[tuple, tuple[RunBundle, pd.DataFrame]] = {}

    def sessions(self) -> list[dict]:
        """Every session, newest first: its session.json plus session_id and n_runs."""
        found = []
        for path in self.root.glob(f"*/{SESSION_FILE}"):
            session = read_session(path.parent)
            session["session_id"] = path.parent.name
            session.setdefault("label", path.parent.name)
            session["n_runs"] = sum(1 for _ in path.parent.glob(f"*/{META_FILE}"))
            found.append(session)
        return sorted(found, key=lambda s: (s.get("created_utc") or "", s["session_id"]), reverse=True)

    def _meta_paths(self, session_id: str | None) -> list[Path]:
        return sorted(self.root.glob(f"{session_id or '*'}/*/{META_FILE}"))

    def run(self, key: str) -> RunBundle:
        meta_path = self.root / key / META_FILE
        mtime = meta_path.stat().st_mtime
        cached = self._runs.get(key)
        if cached is None or cached[0] != mtime:
            cached = (mtime, RunBundle(meta_path.parent))
            self._runs[key] = cached
        return cached[1]

    def stats(self, run: RunBundle, window: Window) -> pd.DataFrame:
        """A run's per-algorithm stats over ``window``: the stored stats when there is no window,
        else computed from the run's tables and kept for the next figure."""
        if window == NO_WINDOW:
            return run.stats
        cached = self._window_stats.get((run.key, window))
        if cached is None or cached[0] is not run:  # not computed yet, or the run was reloaded since
            if len(self._window_stats) >= self.WINDOW_CACHE_SIZE:
                self._window_stats.clear()
            algorithms = crop(run.algorithms, *window) if not run.algorithms.empty else run.algorithms
            cached = (run, compute_stats(algorithms, run.cpu, run.disk, int(run.meta["nthreads"])))
            self._window_stats[(run.key, window)] = cached
        return cached[1]

    def catalog(self, session_id: str | None = None) -> pd.DataFrame:
        """One row per run of a session (every session if None), from meta.json files only (no
        tables are read)."""
        rows = []
        for meta_path in self._meta_paths(session_id):
            run = self.run(f"{meta_path.parent.parent.name}/{meta_path.parent.name}")
            meta = run.meta
            row = {column: meta.get(column) for column in CATALOG_COLUMNS}
            row["key"], row["session"] = run.key, run.session_id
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
    keys: list[str] = field(default_factory=list)  # run keys, <session>/<run_id>
    window: Window = NO_WINDOW

    @cached_property
    def runs(self) -> list[RunBundle]:
        return [self.store.run(key) for key in self.keys]

    @property
    def run_ids(self) -> list[str]:
        return [run.run_id for run in self.runs]

    def __len__(self) -> int:
        return len(self.keys)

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
