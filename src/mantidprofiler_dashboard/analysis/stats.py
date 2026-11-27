"""Per-algorithm statistics, built so that runs can be merged by simple aggregation.

Every column in a stats table is *additive* (or a min/max), so merging any selection of runs is a
groupby over the algorithm name with the rule in ``AGGREGATIONS``. Ratios such as CPU utilisation are
only computed afterwards, from the merged sums, by ``derive``. This keeps merges exact (no averages
of averages), cheap (one row per algorithm and run), and correct across machines with different
thread counts.

Units: seconds, cores (1 = one core busy), MB for memory, GB for disk volume.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

# Increase when the way stats are computed changes, so stored stats get rebuilt (``reindex``).
ANALYSIS_VERSION = 1

AGGREGATIONS = {
    "calls": "sum",
    "total_s": "sum",  # wall time inside the algorithm, children included
    "self_s": "sum",  # wall time inside the algorithm while none of its children run
    "min_call_s": "min",
    "max_call_s": "max",
    # CPU log, over self time. NaN for runs without a CPU log.
    "cpu_observed_s": "sum",  # self time covered by the CPU log
    "cpu_core_s": "sum",  # integral of CPU use, in core-seconds
    "capacity_core_s": "sum",  # cpu_observed_s * threads available to the run
    "rss_mb_s": "sum",  # integral of resident memory, in MB-seconds
    # disk log, over self time. NaN for runs without a disk log.
    "disk_observed_s": "sum",
    "disk_read_gb": "sum",
    "disk_write_gb": "sum",
}
STAT_COLUMNS = list(AGGREGATIONS)


def self_intervals(algorithms: pd.DataFrame) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Intervals during which each record runs but none of its children do.

    Returns (row positions, starts, ends). Children are merged first, so overlapping children are
    not subtracted twice and self time is never negative.
    """
    start = algorithms["start"].to_numpy()
    end = algorithms["end"].to_numpy()
    parent = algorithms["parent"].to_numpy()
    position = pd.Series(np.arange(len(algorithms)), index=algorithms["record_id"].to_numpy())

    has_parent = parent >= 0
    children: dict[int, list[int]] = {}
    for child, par in zip(np.flatnonzero(has_parent), position.loc[parent[has_parent]].to_numpy()):
        children.setdefault(int(par), []).append(int(child))

    owners, starts, ends = [], [], []
    leaves = np.setdiff1d(np.arange(len(algorithms)), np.fromiter(children, dtype=np.int64, count=len(children)))
    owners.append(leaves)
    starts.append(start[leaves])
    ends.append(end[leaves])
    for row, kids in children.items():
        cursor, row_end = start[row], end[row]
        for k_start, k_end in sorted((max(start[k], cursor), min(end[k], row_end)) for k in kids):
            if k_start > cursor:
                owners.append(np.array([row]))
                starts.append(np.array([cursor]))
                ends.append(np.array([k_start]))
            cursor = max(cursor, k_end)
        if row_end > cursor:
            owners.append(np.array([row]))
            starts.append(np.array([cursor]))
            ends.append(np.array([row_end]))
    return np.concatenate(owners), np.concatenate(starts), np.concatenate(ends)


def _cumulative_rate(t: np.ndarray, rate: np.ndarray) -> np.ndarray:
    # each sample is the average rate over the interval since the previous sample
    return np.concatenate([[0.0], np.cumsum(rate[1:] * np.diff(t))])


def _cumulative_level(t: np.ndarray, level: np.ndarray) -> np.ndarray:
    # each sample is an instantaneous value: linear between samples
    return np.concatenate([[0.0], np.cumsum(0.5 * (level[1:] + level[:-1]) * np.diff(t))])


def _integrate(t: np.ndarray, cumulative: np.ndarray, a: np.ndarray, b: np.ndarray) -> np.ndarray:
    return np.interp(b, t, cumulative) - np.interp(a, t, cumulative)


def _observed(t: np.ndarray, a: np.ndarray, b: np.ndarray) -> np.ndarray:
    # part of [a, b] covered by the samples
    return np.clip(np.minimum(b, t[-1]) - np.maximum(a, t[0]), 0.0, None)


def compute_stats(
    algorithms: pd.DataFrame, cpu: pd.DataFrame | None, disk: pd.DataFrame | None, nthreads: int
) -> pd.DataFrame:
    """One row per algorithm name with the columns in ``AGGREGATIONS``.

    ``algorithms`` needs record_id, parent, name, start, end (seconds, run time base); ``cpu`` needs
    t, cpu_percent, rss_mb; ``disk`` needs t, read_gbps, write_gbps (GB/s).
    """
    if algorithms.empty:
        return pd.DataFrame(columns=["algorithm", *STAT_COLUMNS])

    duration = (algorithms["end"] - algorithms["start"]).to_numpy()
    per_record = pd.DataFrame({"algorithm": algorithms["name"].to_numpy(), "duration": duration})
    owners, a, b = self_intervals(algorithms)
    sums = {"self_s": b - a}

    if cpu is not None and len(cpu) > 1:
        t = cpu["t"].to_numpy()
        cores = cpu["cpu_percent"].to_numpy() / 100.0
        sums["cpu_observed_s"] = _observed(t, a, b)
        sums["cpu_core_s"] = _integrate(t, _cumulative_rate(t, cores), a, b)
        sums["capacity_core_s"] = sums["cpu_observed_s"] * nthreads
        sums["rss_mb_s"] = _integrate(t, _cumulative_level(t, cpu["rss_mb"].to_numpy()), a, b)
    if disk is not None and len(disk) > 1:
        t = disk["t"].to_numpy()
        sums["disk_observed_s"] = _observed(t, a, b)
        sums["disk_read_gb"] = _integrate(t, _cumulative_rate(t, disk["read_gbps"].to_numpy()), a, b)
        sums["disk_write_gb"] = _integrate(t, _cumulative_rate(t, disk["write_gbps"].to_numpy()), a, b)

    intervals = pd.DataFrame(sums).groupby(owners).sum()
    per_record = per_record.join(intervals)  # rows without any self interval get NaN
    per_record["self_s"] = per_record["self_s"].fillna(0.0)

    grouped = per_record.groupby("algorithm", sort=False)
    stats = pd.DataFrame(
        {
            "calls": grouped.size(),
            "total_s": grouped["duration"].sum(),
            "min_call_s": grouped["duration"].min(),
            "max_call_s": grouped["duration"].max(),
        }
    )
    for column in STAT_COLUMNS:
        if column in per_record and column not in stats:
            stats[column] = grouped[column].sum()
    for column in STAT_COLUMNS:
        if column not in stats:
            stats[column] = np.nan
    return stats[STAT_COLUMNS].reset_index()


def crop(algorithms: pd.DataFrame, start: float | None, end: float | None) -> pd.DataFrame:
    """The records that overlap [start, end], clipped to it (None = no limit).

    A child always lies inside its parent, so a kept child keeps its parent and the call tree stays
    whole. Stats of the result count only what happened inside the window: a call that straddles a
    boundary counts as one call, with the part of its time inside.
    """
    lo = -np.inf if start is None else start
    hi = np.inf if end is None else end
    kept = algorithms[(algorithms["end"] > lo) & (algorithms["start"] < hi)]
    return kept.assign(start=kept["start"].clip(lower=lo), end=kept["end"].clip(upper=hi))


def cpu_in_window(
    cpu: pd.DataFrame | None, nthreads: int, start: float | None, end: float | None
) -> tuple[float, float] | None:
    """(core-seconds used, core-seconds available) over [start, end] of a run's CPU log, the same
    totals a run's meta.json holds for the whole run. None without a usable CPU log."""
    if cpu is None or len(cpu) < 2:
        return None
    t = cpu["t"].to_numpy()
    a = np.array([t[0] if start is None else max(start, t[0])])
    b = np.array([t[-1] if end is None else min(end, t[-1])])
    if b[0] <= a[0]:
        return None
    used = _integrate(t, _cumulative_rate(t, cpu["cpu_percent"].to_numpy() / 100.0), a, b)[0]
    return float(used), float((b - a)[0] * nthreads)


def merge_stats(stats: pd.DataFrame) -> pd.DataFrame:
    """Merge per-run stats (one row per run and algorithm, with a run_id column) into one row per
    algorithm. Adds n_runs, the number of runs the algorithm appears in."""
    grouped = stats.groupby("algorithm", sort=False)
    parts = []
    for rule in ("sum", "min", "max"):
        columns = [c for c, r in AGGREGATIONS.items() if r == rule]
        if rule == "sum":
            parts.append(grouped[columns].sum(min_count=1))  # all-NaN stays NaN
        else:
            parts.append(getattr(grouped[columns], rule)())
    merged = pd.concat(parts, axis=1)[STAT_COLUMNS]
    merged["n_runs"] = grouped["run_id"].nunique() if "run_id" in stats else 1
    return merged.reset_index()


def derive(stats: pd.DataFrame) -> pd.DataFrame:
    """Add ratio columns to a (merged or single-run) stats table."""
    out = stats.copy()
    with np.errstate(divide="ignore", invalid="ignore"):
        out["mean_call_s"] = out["total_s"] / out["calls"]
        out["self_fraction"] = out["self_s"] / out["self_s"].sum()
        out["cpu_utilisation"] = out["cpu_core_s"] / out["capacity_core_s"]  # fraction of available cores
        out["cores_used"] = out["cpu_core_s"] / out["cpu_observed_s"]
        out["mean_rss_mb"] = out["rss_mb_s"] / out["cpu_observed_s"]
        out["disk_gbps"] = (out["disk_read_gb"] + out["disk_write_gb"]) / out["disk_observed_s"]
    return out.replace([np.inf, -np.inf], np.nan)
