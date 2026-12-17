"""Turn the raw files of a profiled run into a run bundle, and rebuild derived data."""

from __future__ import annotations

import json
import re
import shutil
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd

from mantidprofiler_dashboard import __version__
from mantidprofiler_dashboard.analysis.stats import ANALYSIS_VERSION, compute_stats, cpu_in_window
from mantidprofiler_dashboard.analysis.tree import nest
from mantidprofiler_dashboard.io import bundle
from mantidprofiler_dashboard.io.raw import (
    DEFAULT_CPU,
    DEFAULT_DISK,
    DEFAULT_TIMINGS,
    SampledLog,
    Timings,
    parse_cpu_log,
    parse_disk_log,
    parse_timings,
)

# Optional file next to the raw files with extra description, e.g.
# {"script": "reduce.py", "host": "ndw123", "mantid_version": "6.14", "tags": ["nightly"]}
RUN_META_FILE = "run_meta.json"

# raw disk columns -> bundle columns
_DISK_COLUMNS = {
    "read_chars": "read_gbps",
    "write_chars": "write_gbps",
    "read_bytes": "read_storage_gbps",
    "write_bytes": "write_storage_gbps",
}
DISK_UNITS = {"Gbps": 1.0 / 8.0, "GBps": 1.0}  # factor to GB/s
# disk_unit as mantidprofiler's run mode writes it in run_meta.json -> the names above
RUN_META_DISK_UNITS = {"Gb/s": "Gbps", "GB/s": "GBps", "Gbps": "Gbps", "GBps": "GBps"}

# Peak CPU is averaged over this long: single samples can be far above the real use, because the
# system counts CPU time in steps of 10 ms and samples can be much closer together than that.
PEAK_WINDOW_S = 0.1
# Only an excess over these margins is reported, as the averaged peak can still overshoot a little.
GUESSED_CPU_MARGIN = 1.05  # CPU count taken from the MAX_THREAD header, which is often wrong
GIVEN_CPU_MARGIN = 1.25  # CPU count given with --nthreads, in run_meta.json, or fixed by hand in meta.json


def _slug(text: str) -> str:
    return re.sub(r"[^A-Za-z0-9._-]+", "-", text).strip("-") or "run"


def resolve_sources(
    source: Path, cpu: Path | None = None, disk: Path | None = None
) -> tuple[Path, Path | None, Path | None]:
    """``source`` is the timings file, or a folder holding files with the default names."""
    if source.is_dir():
        folder = source
        timings = folder / DEFAULT_TIMINGS
        cpu = cpu or (folder / DEFAULT_CPU if (folder / DEFAULT_CPU).exists() else None)
        disk = disk or (folder / DEFAULT_DISK if (folder / DEFAULT_DISK).exists() else None)
    else:
        timings = source
    if not timings.exists():
        raise FileNotFoundError(f"timings file not found: {timings}")
    return timings, cpu, disk


def peak_cpu_percent(cpu: pd.DataFrame) -> float:
    """Highest CPU use averaged over PEAK_WINDOW_S, in % (100 = one core)."""
    t = cpu["t"].to_numpy()
    if len(t) < 2 or t[-1] - t[0] < PEAK_WINDOW_S:
        return float(cpu["cpu_percent"].max())
    used = np.concatenate([[0.0], np.cumsum(cpu["cpu_percent"].to_numpy()[1:] * np.diff(t))])  # %·s
    grid = np.arange(t[0], t[-1], PEAK_WINDOW_S / 4)
    later = np.interp(grid + PEAK_WINDOW_S, t, used)
    return float(np.max(later - np.interp(grid, t, used)) / PEAK_WINDOW_S)


def cpu_count_warnings(cpu: pd.DataFrame | None, nthreads: int, header_max_threads: int) -> list[str]:
    """Warn when the run used clearly more CPU than ``nthreads`` CPUs can deliver.

    MAX_THREAD in the timings header is the OpenMP limit of whichever thread logged the first
    algorithm, which can be a startup thread with a lower limit, so a count that equals it is treated
    as a guess and checked more strictly than one that was given.
    """
    if cpu is None or cpu.empty:
        return []
    peak = peak_cpu_percent(cpu)
    if nthreads == (header_max_threads or 1):
        if peak > nthreads * 100.0 * GUESSED_CPU_MARGIN:
            return [
                f"peak CPU {peak:.0f}% is more than {nthreads} CPU(s) can deliver, and that count is only the "
                "MAX_THREAD header of the timings file: re-import with --nthreads"
            ]
    elif peak > nthreads * 100.0 * GIVEN_CPU_MARGIN:
        return [
            f"peak CPU {peak:.0f}% is well above what {nthreads} CPU(s) can deliver: check the CPU count "
            "(--nthreads, run_meta.json, or nthreads in meta.json followed by reindex --force)"
        ]
    return []


def skipped_line_warnings(sources: dict) -> list[str]:
    """One warning per raw file with lines that could not be read (counts from meta.json "sources")."""
    counts = {"timings": "skipped_timing_lines", "CPU": "skipped_cpu_lines", "disk": "skipped_disk_lines"}
    return [
        f"{sources[key]} line(s) of the {name} log could not be read and were left out"
        for name, key in counts.items()
        if sources.get(key)
    ]


def default_session_id(timings_path: Path) -> str:
    """The batch folder a run folder sits in (``<batch>/<run>/algotimeregister.out``), as written by
    profile_runs.py: its timestamp name is unique and sorts by date."""
    return _slug(timings_path.resolve().parent.parent.name or "default")


def ensure_session(runs_dir: Path, session_id: str, label: str | None = None, batch_dir: Path | None = None) -> Path:
    """Create the session folder and its session.json, or update the label of an existing one.

    session.json fields: session_id, label, created_utc, imported_utc, and whatever the batch's own
    session.json (written next to the run folders by profile_runs.py, or later by the benchmark
    service) says: host, targets, mantid_version, and in time commit_sha, runner_image, batch_id ...
    """
    session_dir = Path(runs_dir) / session_id
    session_dir.mkdir(parents=True, exist_ok=True)
    path = session_dir / bundle.SESSION_FILE
    if path.exists():
        session = bundle.read_session(session_dir)
    else:
        recorded = batch_dir / bundle.SESSION_FILE if batch_dir is not None else None
        session = json.loads(recorded.read_text()) if recorded is not None and recorded.exists() else {}
        session.setdefault("created_utc", datetime.now(tz=timezone.utc).isoformat(timespec="seconds"))
        session.update(session_id=session_id, imported_utc=datetime.now(tz=timezone.utc).isoformat(timespec="seconds"))
    if label:
        session["label"] = label
    session.setdefault("label", session_id)
    bundle.write_session(session_dir, session)
    return session_dir


def _tables(
    timings: Timings, cpu_log: SampledLog | None, disk_log: SampledLog | None, disk_unit: str
) -> tuple[float, pd.DataFrame, pd.DataFrame | None, pd.DataFrame | None]:
    """The run's start (epoch s) and its algorithms, CPU and disk tables, in seconds from that start.

    The start is the CPU monitor's, as in mantidprofiler, or Mantid's when there is no CPU log.
    """
    t0_ns = timings.start_point_ns
    if cpu_log is not None and cpu_log.start_epoch is not None:
        t0_ns = int(round(cpu_log.start_epoch * 1e9))
    offset_ns = timings.start_point_ns - t0_ns  # integers, so no precision is lost on epoch ns
    records = timings.records
    algorithms = nest(
        pd.DataFrame(
            {
                "thread_id": records["thread_id"],
                "name": records["name"],
                "start": (records["start_ns"].to_numpy() + offset_ns) / 1e9,
                "end": (records["end_ns"].to_numpy() + offset_ns) / 1e9,
            }
        )
    )
    t0 = t0_ns / 1e9
    cpu = None
    if cpu_log is not None and not cpu_log.samples.empty:
        cpu = cpu_log.samples.assign(t=cpu_log.samples["t"] - t0)
    disk = None
    if disk_log is not None and not disk_log.samples.empty:
        disk = pd.DataFrame({"t": disk_log.samples["t"] - t0})
        for raw_name, name in _DISK_COLUMNS.items():
            disk[name] = disk_log.samples[raw_name] * DISK_UNITS[disk_unit]
    return t0, algorithms, cpu, disk


def _new_run_dir(session_dir: Path, run_id: str) -> Path:
    """Create the run's folder, adding -2, -3, ... to its name if it is taken."""
    run_dir, suffix = session_dir / run_id, 1
    while run_dir.exists():
        suffix += 1
        run_dir = session_dir / f"{run_id}-{suffix}"
    run_dir.mkdir()
    return run_dir


def _run_meta_disk_unit(extra: dict) -> str | None:
    """The disk unit recorded in run_meta.json, as one of DISK_UNITS, or None if not recorded."""
    recorded = extra.get("disk_unit")
    if recorded is None:
        return None
    if recorded not in RUN_META_DISK_UNITS:
        raise ValueError(
            f"{RUN_META_FILE}: unknown disk_unit {recorded!r}, expected one of {list(RUN_META_DISK_UNITS)}"
        )
    return RUN_META_DISK_UNITS[recorded]


def _named_run_dir(session_dir: Path, run_id: str) -> Path:
    """Create the run's folder with exactly this name: the dashboard joins it to the database's run_id.
    A folder with a meta.json is a finished import, and is refused rather than renamed, so a run is
    never imported twice. A folder without one is what a failed or interrupted import left behind
    (meta.json is written last), so it is removed and the import starts again."""
    run_dir = session_dir / _slug(run_id)
    if (run_dir / bundle.META_FILE).exists():
        raise FileExistsError(f"{run_dir} has already been imported")
    if run_dir.exists():
        shutil.rmtree(run_dir)
    run_dir.mkdir()
    return run_dir


def import_run(
    source: Path,
    runs_dir: Path,
    session: str | None = None,
    session_label: str | None = None,
    cpu_path: Path | None = None,
    disk_path: Path | None = None,
    label: str | None = None,
    script: str | None = None,
    host: str | None = None,
    tags: list[str] | None = None,
    disk_unit: str | None = None,
    nthreads: int | None = None,
    copy_raw: bool = False,
    run_id: str | None = None,
) -> Path:
    """Import one run into a session (default: the batch folder it was recorded in) and return its
    bundle folder. With ``run_id`` the folder gets exactly that name, as the transform needs
    (``<batch_id>/<run_id>/``); without it, ``<start time>_<label>``."""
    timings_path, cpu_path, disk_path = resolve_sources(Path(source), cpu_path, disk_path)
    extra = {}
    run_meta_path = timings_path.parent / RUN_META_FILE
    if run_meta_path.exists():
        extra = json.loads(run_meta_path.read_text())
    # given as an argument > run_meta.json > the default
    disk_unit = disk_unit or _run_meta_disk_unit(extra) or "Gbps"

    timings = parse_timings(timings_path)
    cpu_log = parse_cpu_log(cpu_path) if cpu_path else None
    disk_log = parse_disk_log(disk_path) if disk_path else None
    t0, algorithms, cpu, disk = _tables(timings, cpu_log, disk_log, disk_unit)
    # only now that the files have been read, so that a failed import leaves no empty session
    batch_dir = timings_path.resolve().parent.parent
    session_id = _slug(session) if session else default_session_id(timings_path)
    session_dir = ensure_session(runs_dir, session_id, session_label, None if session else batch_dir)

    # given as an argument > run_meta.json (nthreads from profile_runs.py, cpus from mantidprofiler's
    # run mode) > the timings header's MAX_THREAD, which is often wrong
    nthreads = int(nthreads or extra.get("nthreads") or extra.get("cpus") or timings.max_threads or 1)
    sources = {
        "timings": str(timings_path.resolve()),
        "cpu": str(cpu_path.resolve()) if cpu_path else None,
        "disk": str(disk_path.resolve()) if disk_path else None,
        "skipped_timing_lines": timings.skipped_lines,
        "skipped_cpu_lines": cpu_log.skipped_lines if cpu_log else 0,
        "skipped_disk_lines": disk_log.skipped_lines if disk_log else 0,
    }
    warnings = cpu_count_warnings(cpu, nthreads, timings.max_threads) + skipped_line_warnings(sources)
    stats = compute_stats(algorithms, cpu, disk, nthreads)

    ends = [algorithms["end"].max() if len(algorithms) else 0.0]
    if cpu is not None:
        ends.append(cpu["t"].iloc[-1])
    duration = float(max(ends))
    whole_run = cpu_in_window(cpu, nthreads, None, None)
    run_cpu_core_s = whole_run[0] if whole_run else None

    start = datetime.fromtimestamp(t0, tz=timezone.utc)
    label = label or extra.get("label") or timings_path.parent.name or timings_path.stem
    if run_id is not None:
        run_dir = _named_run_dir(session_dir, run_id)
    else:
        run_dir = _new_run_dir(session_dir, f"{start.strftime('%Y%m%dT%H%M%S')}_{_slug(label)}")

    meta = {
        "run_id": run_dir.name,
        "label": label,
        "script": script or extra.get("script"),
        "host": host or extra.get("host"),
        "mantid_version": extra.get("mantid_version"),
        "tags": sorted(set((tags or []) + list(extra.get("tags", [])))),
        "notes": extra.get("notes"),
        "start_epoch": t0,
        "start_utc": start.isoformat(timespec="seconds"),
        "duration_s": duration,
        "nthreads": nthreads,
        "header_max_threads": timings.max_threads,
        "warnings": warnings,
        "n_records": int(len(algorithms)),
        "n_algorithms": int(algorithms["name"].nunique()) if len(algorithms) else 0,
        "has_cpu": cpu is not None,
        "has_disk": disk is not None,
        "raw_disk_unit": disk_unit if disk is not None else None,
        # whole-run CPU totals, additive across runs (fill factor = cpu_core_s / capacity_core_s)
        "cpu_core_s": run_cpu_core_s,
        "capacity_core_s": duration * nthreads if run_cpu_core_s is not None else None,
        "peak_rss_mb": peak_rss_mb(cpu),  # largest resident memory the CPU monitor saw
        "sources": sources,
        "imported_utc": datetime.now(tz=timezone.utc).isoformat(timespec="seconds"),
        "bundle_version": bundle.BUNDLE_VERSION,
        "analysis_version": ANALYSIS_VERSION,
        "dashboard_version": __version__,
    }

    bundle.write_table(run_dir, "algorithms", algorithms)
    bundle.write_table(run_dir, "cpu", cpu)
    bundle.write_table(run_dir, "disk", disk)
    bundle.write_table(run_dir, "stats", stats)
    if copy_raw:
        raw_dir = run_dir / "raw"
        raw_dir.mkdir()
        for path in (timings_path, cpu_path, disk_path, run_meta_path if extra else None):
            if path:
                shutil.copy2(path, raw_dir / path.name)
    bundle.write_meta(run_dir, meta)  # last: a folder only counts as a run once meta.json exists
    return run_dir


def peak_rss_mb(cpu: pd.DataFrame | None) -> float | None:
    """A run's peak resident memory in MB, from its CPU table; None without one."""
    return float(cpu["rss_mb"].max()) if cpu is not None and len(cpu) else None


def reindex(runs_dir: Path, force: bool = False) -> list[str]:
    """Rebuild the call tree, stats.parquet and the CPU count warnings for runs analysed with an older
    ANALYSIS_VERSION (every run with ``force``), and peak_rss_mb in meta.json. Returns the run keys
    (session/run)."""
    rebuilt = []
    for meta_path in sorted(Path(runs_dir).glob(f"*/*/{bundle.META_FILE}")):
        run = bundle.RunBundle(meta_path.parent)
        if not force and run.meta.get("analysis_version") == ANALYSIS_VERSION:
            continue
        nthreads = int(run.meta["nthreads"])  # may have been corrected by hand in meta.json
        algorithms = nest(run.algorithms.drop(columns=["record_id", "parent", "depth"]))
        stats = compute_stats(algorithms, run.cpu, run.disk, nthreads)
        bundle.write_table(run.dir, "algorithms", algorithms)
        bundle.write_table(run.dir, "stats", stats)
        meta = dict(run.meta, analysis_version=ANALYSIS_VERSION)
        # redo the warnings, as nthreads may have changed
        header_max_threads = int(meta.get("header_max_threads") or 0)
        meta["warnings"] = cpu_count_warnings(run.cpu, nthreads, header_max_threads) + skipped_line_warnings(
            meta.get("sources", {})
        )
        if meta.get("cpu_core_s") is not None:
            meta["capacity_core_s"] = meta["duration_s"] * nthreads
        meta["peak_rss_mb"] = peak_rss_mb(run.cpu)
        bundle.write_meta(run.dir, meta)
        rebuilt.append(run.key)
    return rebuilt
