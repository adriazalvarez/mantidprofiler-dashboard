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
    status = catalog["handler_status"]
    runs = pd.DataFrame(
        {
            "session": catalog["session"],
            "runner_image": catalog["runner_image"].astype(object).where(catalog["runner_image"].notna(), ""),
            "script": catalog["script"],
            "elapsed_seconds": catalog["elapsed_seconds"].astype(float),
            "duration_s": catalog["duration_s"].astype(float),
            "finished": status.isna() | (status == SUCCESSFUL),  # no status: files only
        }
    )

    rows = []
    for (session, image, script), group in runs.groupby(["session", "runner_image", "script"], sort=False):
        finished = group[group["finished"]]
        source = next((c for c in ("elapsed_seconds", "duration_s") if finished[c].notna().any()), None)
        times = finished[source].dropna() if source else pd.Series(dtype=float)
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
