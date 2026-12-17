"""Access to a folder of sessions of run bundles, and selections of runs for the figures.

With a database (``catalog_db``), the database decides which sessions and runs exist: a session is a
benchmark batch and a run is a row of it, joined to its folder ``<batch_id>/<run_id>/`` when it has
one. Without a database, the folders alone do.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from functools import cached_property
from pathlib import Path

import pandas as pd

from mantidprofiler_dashboard.analysis.stats import compute_stats, cpu_in_window, crop, derive, merge_stats
from mantidprofiler_dashboard.catalog_db import DatabaseCatalog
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
    "cpu_core_s",  # CPU work of the run, core-seconds (profiled runs)
    "peak_rss_mb",  # peak resident memory of the run, MB (profiled runs; older ones after reindex)
    "host",
    "mantid_version",
    "has_cpu",
    "has_disk",
    "warnings",
    # from the database (runner_image and repeat_id also from meta.json, if a sample copy wrote them)
    "group",  # <script> · <image>: the repeats of one script on one image
    "image",  # runner_image shortened by short_image
    "runner_image",
    "repeat_id",
    "handler_status",
    "status_message",
    "elapsed_seconds",
    "has_profile",  # False for a run the database lists but that left no folder, e.g. a failed one
]


class RunStore:
    """Sessions of runs in ``root`` (``<root>/<session>/<run>/``). Bundles are cached and reloaded
    only when their meta.json changes. A run is addressed by its key, ``<session>/<run_id>``.

    Given a ``database``, sessions and runs come from it instead (see the module docstring)."""

    WINDOW_CACHE_SIZE = 2000  # windowed stats tables kept, one per run and window

    def __init__(self, root: Path | str, database: DatabaseCatalog | None = None):
        self.root = Path(root)
        self.database = database
        self._runs: dict[str, tuple[float, RunBundle]] = {}
        self._window_stats: dict[tuple, tuple[RunBundle, pd.DataFrame]] = {}

    def sessions(self) -> list[dict]:
        """Every session, newest first: session_id, label, n_runs and created_utc, at least."""
        if self.database is not None:
            return [_batch_session(batch) for batch in self.database.batches().to_dict("records")]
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
        """One row per run of a session (every session if None). No tables are read: only meta.json
        files, and the database if there is one."""
        database = self.database
        if database is None:
            return self._folder_catalog(session_id)
        batch_ids = [session_id] if session_id else [s["session_id"] for s in self.sessions()]
        frames = [self._batch_catalog(database, batch_id) for batch_id in batch_ids]
        return pd.concat(frames, ignore_index=True) if frames else pd.DataFrame(columns=CATALOG_COLUMNS)

    def _batch_catalog(self, database: DatabaseCatalog, batch_id: str) -> pd.DataFrame:
        """A batch's runs as the database lists them, each with its folder's meta.json values if it
        has a folder. A folder with no row is left out."""
        folders = {row["key"]: row for row in self._folder_catalog(batch_id).to_dict("records")}
        rows = []
        for run in database.runs(batch_id).to_dict("records"):
            key = f"{batch_id}/{run['run_id']}"
            row = folders.get(key) or dict.fromkeys(CATALOG_COLUMNS)
            group = f"{Path(run['script_path']).stem} · {short_image(run['runner_image'])}"
            row.update(
                key=key,
                session=batch_id,
                run_id=str(run["run_id"]),
                label=f"{group} · repeat {run['repeat_id']}",
                script=run["script_path"],
                group=group,
                image=short_image(run["runner_image"]),
                runner_image=run["runner_image"],
                repeat_id=run["repeat_id"],
                handler_status=run["handler_status"],
                status_message=run["status_message"],
                elapsed_seconds=run["elapsed_seconds"],
                has_profile=key in folders,
            )
            rows.append(row)
        return pd.DataFrame(rows, columns=CATALOG_COLUMNS)

    def _folder_catalog(self, session_id: str | None) -> pd.DataFrame:
        """One row per run folder of a session (every session if None), from its meta.json."""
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
            row["has_profile"] = True
            rows.append(row)
        return pd.DataFrame(rows, columns=CATALOG_COLUMNS)


def short_image(image: str | None) -> str:
    """A runner image's name without its registry and owner, and a digest cut to 7 characters, as git
    shortens commits: ``ghcr.io/fiaisis/mantid@sha256:7bf359f7...`` becomes ``mantid@7bf359f``, and
    ``sample.local/mantid:A`` becomes ``mantid:A``."""
    if not image:
        return ""
    name = image.rsplit("/", 1)[-1]
    if "@" in name:
        name, digest = name.split("@", 1)
        name = f"{name}@{digest.split(':', 1)[-1][:7]}"
    return name


def _batch_session(batch: dict) -> dict:
    """A database batch as a session: labelled by how it was started and on which commit, e.g.
    ``push · 3f2c9a4``, since a batch has no session.json of its own to name it."""
    created = pd.Timestamp(batch["created_at"]).tz_convert("UTC")
    label = " · ".join(part for part in (batch["event"], (batch["commit_sha"] or "")[:7]) if part)
    return {
        "session_id": batch["batch_id"],
        "label": label or batch["batch_id"],
        "n_runs": int(batch["n_runs"]),
        "n_failed": int(batch["n_failed"]),
        "created_utc": created.isoformat(),
        "repository": batch["repository"],
    }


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
