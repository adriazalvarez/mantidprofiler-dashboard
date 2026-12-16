"""Comparison of run sets: the runs of one batch on one runner image.

A run's time is its benchmark's ``elapsed_seconds`` (database): the time of the benchmark function only.
A script's repeats fall back to their profiles' ``duration_s`` (profiler start to end, so including start-up)
only when none of them has ``elapsed_seconds``. The two are never averaged together.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

SUCCESSFUL = "SUCCESSFUL"  # handler_status of a run that finished

SUMMARY_COLUMNS = ["session", "runner_image", "script", "mean_s", "spread", "n_ok", "n_failed", "time_source"]
TIME_COLUMNS = ["session", "runner_image", "script", "time_s", "time_source"]


def _runs(catalog: pd.DataFrame) -> pd.DataFrame:
    """The catalog columns used here, with runs without a runner image under ``""``."""
    status = catalog["handler_status"]
    return pd.DataFrame(
        {
            "session": catalog["session"],
            "runner_image": catalog["runner_image"].astype(object).where(catalog["runner_image"].notna(), ""),
            "script": catalog["script"],
            "elapsed_seconds": catalog["elapsed_seconds"].astype(float),
            "duration_s": catalog["duration_s"].astype(float),
            "finished": status.isna() | (status == SUCCESSFUL),  # no status: files only
        }
    )


def _repeat_groups(catalog: pd.DataFrame):
    """``(session, runner_image, script), runs, time_source, times`` for each script of each run set.

    ``times`` are those of the successful repeats, all from ``time_source``: the first of ``elapsed_seconds``
    and ``duration_s`` that any of them has (None when none has either).
    """
    for names, group in _runs(catalog).groupby(["session", "runner_image", "script"], sort=False):
        finished = group[group["finished"]]
        source = next((c for c in ("elapsed_seconds", "duration_s") if finished[c].notna().any()), None)
        times = finished[source].dropna() if source else pd.Series(dtype=float)
        yield names, group, source, times


def summarise_repeats(catalog: pd.DataFrame) -> pd.DataFrame:
    """One row per run set and script, from a catalog of runs (``RunStore.catalog``).

    - ``mean_s``: mean time of the successful repeats.
    - ``spread``: (max - min) / mean of those times; NaN with fewer than two.
    - ``n_ok``, ``n_failed``: successful repeats, and the others (not successful, or without a time
      from ``time_source``).
    - ``time_source``: ``elapsed_seconds``, ``duration_s``, or None when no repeat has a time.

    Runs without a runner image are grouped under ``""``.
    """
    if catalog.empty:
        return pd.DataFrame(columns=SUMMARY_COLUMNS)
    rows = []
    for (session, image, script), group, source, times in _repeat_groups(catalog):
        mean = times.mean() if len(times) else np.nan
        rows.append(
            {
                "session": session,
                "runner_image": image,
                "script": script,
                "mean_s": mean,
                "spread": (times.max() - times.min()) / mean if len(times) >= 2 and mean > 0 else np.nan,
                "n_ok": len(times),
                "n_failed": len(group) - len(times),
                "time_source": source,
            }
        )
    return pd.DataFrame(rows, columns=SUMMARY_COLUMNS)


def script_times(catalog: pd.DataFrame, average: bool = True) -> pd.DataFrame:
    """Times of the successful repeats, as in ``summarise_repeats``: with ``average``, one row per run set
    and script holding their mean; without, one row per repeat. Scripts without a time are left out."""
    if catalog.empty:
        return pd.DataFrame(columns=TIME_COLUMNS)
    if average:
        summary = summarise_repeats(catalog)
        return summary[summary["n_ok"] > 0].rename(columns={"mean_s": "time_s"})[TIME_COLUMNS].reset_index(drop=True)
    rows = [
        {"session": session, "runner_image": image, "script": script, "time_s": time, "time_source": source}
        for (session, image, script), _, source, times in _repeat_groups(catalog)
        for time in times
    ]
    return pd.DataFrame(rows, columns=TIME_COLUMNS)


def mean_times(summary: pd.DataFrame, run_sets: list[tuple[str, str]]) -> pd.DataFrame:
    """Mean times from ``summarise_repeats``: one row per script, sorted, and one column per run set,
    numbered ``0, 1, ...`` in the order of ``run_sets`` ((session, runner_image) pairs). NaN where a run
    set has no time for a script."""
    column = {run_set: i for i, run_set in enumerate(run_sets)}
    position = [column.get(pair) for pair in zip(summary["session"], summary["runner_image"])]
    selected = summary.assign(column=position).dropna(subset=["column"])
    table = selected.pivot(index="script", columns="column", values="mean_s")
    table.columns = table.columns.astype(int)
    return table.reindex(columns=range(len(run_sets))).sort_index()
