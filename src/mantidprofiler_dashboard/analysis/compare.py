"""Comparison of run sets: the runs of one batch on one runner image.

A run's time is its profile's ``duration_s``: profiler start to end, so including start-up, the same span
as its CPU work. A script's repeats fall back to their benchmark's ``elapsed_seconds`` (database: the time
of the benchmark function only) when none of them has a profile. The two are never averaged together.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

SUCCESSFUL = "SUCCESSFUL"  # handler_status of a run that finished

SUMMARY_COLUMNS = ["session", "runner_image", "script", "mean_s", "spread", "n_ok", "n_failed", "time_source"]
TIME_COLUMNS = ["session", "runner_image", "script", "time_s", "min_s", "max_s", "time_source"]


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

    ``times`` are those of the successful repeats, all from ``time_source``: the first of ``duration_s``
    and ``elapsed_seconds`` that any of them has (None when none has either).
    """
    for names, group in _runs(catalog).groupby(["session", "runner_image", "script"], sort=False):
        finished = group[group["finished"]]
        source = next((c for c in ("duration_s", "elapsed_seconds") if finished[c].notna().any()), None)
        times = finished[source].dropna() if source else pd.Series(dtype=float)
        yield names, group, source, times


def summarise_repeats(catalog: pd.DataFrame) -> pd.DataFrame:
    """One row per run set and script, from a catalog of runs (``RunStore.catalog``).

    - ``mean_s``: mean time of the successful repeats.
    - ``spread``: (max - min) / mean of those times; NaN with fewer than two.
    - ``n_ok``, ``n_failed``: successful repeats, and the others (not successful, or without a time
      from ``time_source``).
    - ``time_source``: ``duration_s``, ``elapsed_seconds``, or None when no repeat has a time.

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
    and script holding their mean (``time_s``) and the fastest and slowest (``min_s``, ``max_s``); without,
    one row per repeat (all three its time). Scripts without a time are left out."""
    rows = []
    for (session, image, script), _, source, times in _repeat_groups(catalog) if not catalog.empty else []:
        values = [(times.mean(), times.min(), times.max())] if average and len(times) else zip(times, times, times)
        rows += [
            {"session": session, "runner_image": image, "script": script, "time_s": time, "min_s": low,
             "max_s": high, "time_source": source}
            for time, low, high in values
        ]  # fmt: skip
    return pd.DataFrame(rows, columns=TIME_COLUMNS)


RATIO_COLUMNS = [*TIME_COLUMNS, "ratio", "ratio_min", "ratio_max"]
CHANGE_COLUMNS = ["session", "runner_image", "change", "n_scripts", "n_values"]


def ratios_to_baseline(times: pd.DataFrame, baseline: tuple[str, str]) -> pd.DataFrame:
    """``times`` (from ``script_times``) with ``ratio``: each time over the mean time of the same script in the
    ``baseline`` run set ((session, runner_image)), and ``ratio_min``, ``ratio_max`` the same for ``min_s``,
    ``max_s``. Kept only for scripts the baseline has a time for, from the same ``time_source``."""
    session, image = baseline
    base = times[(times["session"] == session) & (times["runner_image"] == image)]
    reference = base.groupby(["script", "time_source"])["time_s"].mean()
    keys = pd.MultiIndex.from_frame(times[["script", "time_source"]])
    per_reference = 1 / reference.reindex(keys).to_numpy()
    ratios = times.assign(
        ratio=times["time_s"].to_numpy() * per_reference,
        ratio_min=times["min_s"].to_numpy() * per_reference,
        ratio_max=times["max_s"].to_numpy() * per_reference,
    )
    return ratios.dropna(subset=["ratio"]).reset_index(drop=True)[RATIO_COLUMNS]


def overall_change(ratios: pd.DataFrame, run_sets: list[tuple[str, str]]) -> pd.DataFrame:
    """One row per run set, in the order of ``run_sets``: ``change``, the geometric mean of its ratios minus 1
    (-0.1: 10% faster than the baseline; NaN without ratios), ``n_scripts`` with a ratio and ``n_values``,
    the ratios used."""
    rows = []
    for session, image in run_sets:
        own = ratios[(ratios["session"] == session) & (ratios["runner_image"] == image)]
        change = float(np.exp(np.log(own["ratio"]).mean()) - 1) if len(own) else np.nan
        rows.append(
            {
                "session": session,
                "runner_image": image,
                "change": change,
                "n_scripts": own["script"].nunique(),
                "n_values": len(own),
            }
        )
    return pd.DataFrame(rows, columns=CHANGE_COLUMNS)


SCRIPT_CHANGE_COLUMNS = ["session", "runner_image", "script", "change", "n_ok", "n_runs"]


def script_changes(catalog: pd.DataFrame, run_sets: list[tuple[str, str]], baseline: tuple[str, str]) -> pd.DataFrame:
    """One row per script of each of ``run_sets``, in the order of ``run_sets``: ``change``, the mean time of its
    successful repeats over the baseline's mean minus 1 (NaN when the baseline has no time for the script from
    the same source, or the run set has none), ``n_ok`` successful repeats with a time and ``n_runs`` repeats."""
    summary = summarise_repeats(catalog)
    base = _of(summary[summary["n_ok"] > 0], *baseline)
    rows = []
    for session, image in run_sets:
        own = _of(summary, session, image)
        for script, row in own.iterrows():
            same_clock = script in base.index and base.at[script, "time_source"] == row["time_source"]
            change = row["mean_s"] / base.at[script, "mean_s"] - 1 if same_clock and row["n_ok"] else np.nan
            rows.append(
                {
                    "session": session,
                    "runner_image": image,
                    "script": script,
                    "change": change,
                    "n_ok": int(row["n_ok"]),
                    "n_runs": int(row["n_ok"] + row["n_failed"]),
                }
            )
    return pd.DataFrame(rows, columns=SCRIPT_CHANGE_COLUMNS)


TOTAL_COLUMNS = [
    "session",
    "runner_image",
    "n_time_scripts",
    "time_s",
    "baseline_time_s",
    "n_cpu_scripts",
    "cpu_core_s",
    "baseline_cpu_core_s",
]


def _of(values: pd.DataFrame, session: str, image: str) -> pd.DataFrame:
    """The rows of one run set, indexed by script."""
    return values[(values["session"] == session) & (values["runner_image"] == image)].set_index("script")


def totals(catalog: pd.DataFrame, run_sets: list[tuple[str, str]], baseline: tuple[str, str]) -> pd.DataFrame:
    """One row per run set, in the order of ``run_sets``: the sums of its scripts' times (``time_s``) and CPU
    work (``cpu_core_s``, core-seconds), each script counted once, by the mean of its successful repeats,
    and the baseline's sums over the same scripts.

    Times are summed over the scripts both have a time for from the same source, CPU work over the scripts
    both have a profile for.
    """
    summary = summarise_repeats(catalog)
    timed = summary[summary["n_ok"] > 0]
    runs = _runs(catalog).assign(cpu_core_s=catalog["cpu_core_s"].astype(float)) if not catalog.empty else None
    cpu = (
        runs[runs["finished"]]
        .groupby(["session", "runner_image", "script"])["cpu_core_s"]
        .mean()
        .dropna()
        .reset_index()
        if runs is not None
        else pd.DataFrame(columns=["session", "runner_image", "script", "cpu_core_s"])
    )
    base_time, base_cpu = _of(timed, *baseline), _of(cpu, *baseline)
    rows = []
    for session, image in run_sets:
        own_time, own_cpu = _of(timed, session, image), _of(cpu, session, image)
        common = own_time.index.intersection(base_time.index)
        common = common[
            own_time.loc[common, "time_source"].to_numpy() == base_time.loc[common, "time_source"].to_numpy()
        ]
        common_cpu = own_cpu.index.intersection(base_cpu.index)
        rows.append(
            {
                "session": session,
                "runner_image": image,
                "n_time_scripts": len(common),
                "time_s": own_time.loc[common, "mean_s"].sum(),
                "baseline_time_s": base_time.loc[common, "mean_s"].sum(),
                "n_cpu_scripts": len(common_cpu),
                "cpu_core_s": own_cpu.loc[common_cpu, "cpu_core_s"].sum(),
                "baseline_cpu_core_s": base_cpu.loc[common_cpu, "cpu_core_s"].sum(),
            }
        )
    return pd.DataFrame(rows, columns=TOTAL_COLUMNS)


PEAK_COLUMNS = ["session", "runner_image", "script", "peak_mb", "min_mb", "max_mb", "n_runs", "change"]


def peak_memory(catalog: pd.DataFrame, baseline: tuple[str, str]) -> pd.DataFrame:
    """One row per run set and script whose successful repeats recorded a peak memory (``peak_rss_mb``,
    profiled runs): their mean (``peak_mb``), smallest and largest (``min_mb``, ``max_mb``), how many
    (``n_runs``), and ``change``, the mean over the ``baseline`` run set's mean for the script minus 1 (NaN
    when the baseline has none)."""
    if catalog.empty:
        return pd.DataFrame(columns=PEAK_COLUMNS)
    runs = _runs(catalog).assign(peak=catalog["peak_rss_mb"].astype(float))
    runs = runs[runs["finished"]].dropna(subset=["peak"])
    peaks = (
        runs.groupby(["session", "runner_image", "script"])["peak"]
        .agg(peak_mb="mean", min_mb="min", max_mb="max", n_runs="count")
        .reset_index()
    )
    base = _of(peaks, *baseline)["peak_mb"]
    peaks["change"] = peaks["peak_mb"] / peaks["script"].map(base) - 1
    return peaks[PEAK_COLUMNS]


REPEATS_DISAGREE = 0.10  # a repeat spread above this suggests a problem on the runner
WARNING_KINDS = ["machine", "failed repeats", "missing", "not in baseline", "different clock"]


def _machines(catalog: pd.DataFrame, session: str, image: str) -> list[str]:
    """The CPU counts a run set's runs recorded, ``<nthreads> CPUs``, sorted by count. The host is left out:
    FIA names a new one for every run."""
    images = catalog["runner_image"].astype(object).where(catalog["runner_image"].notna(), "")
    own = catalog[(catalog["session"] == session) & (images == image)].dropna(subset=["nthreads"])
    return [f"{n} CPUs" for n in sorted({int(n) for n in own["nthreads"]})]


def comparison_warnings(
    catalog: pd.DataFrame, run_sets: list[tuple[str, str]], baseline: tuple[str, str]
) -> list[dict]:
    """Reasons to doubt the comparison of ``run_sets`` against ``baseline``, one dict per run set and kind
    (``WARNING_KINDS``), in the order of ``run_sets``: ``run_set``, ``kind`` and ``items`` (scripts, or for
    ``machine`` the run set's machines, with the baseline's in ``baseline_items``).

    - ``machine``: its runs recorded other CPU counts than the baseline's.
    - ``failed repeats``: scripts with some repeats that failed (or have no time) beside successful ones.
      Scripts with no successful repeat are ``missing`` instead.
    - ``missing``: the baseline's scripts it has no time for, so left out of its comparison.
    - ``not in baseline``: its scripts the baseline has no time for, also left out.
    - ``different clock``: scripts timed by another source than in the baseline, also left out.

    The baseline gets only ``failed repeats``.
    """
    if catalog.empty:
        return []
    summary = summarise_repeats(catalog)
    base = _of(summary[summary["n_ok"] > 0], *baseline)
    base_machines = _machines(catalog, *baseline)
    warnings = []
    for session, image in run_sets:
        own = _of(summary, session, image)
        timed = own[own["n_ok"] > 0]
        shared = timed.index.intersection(base.index)
        clocks_differ = timed.loc[shared, "time_source"].to_numpy() != base.loc[shared, "time_source"].to_numpy()
        found = {"failed repeats": list(own.index[(own["n_ok"] > 0) & (own["n_failed"] > 0)])}
        if (session, image) != baseline:
            machines = _machines(catalog, session, image)
            found.update(
                {
                    "machine": machines if machines and base_machines and machines != base_machines else [],
                    "missing": list(base.index.difference(timed.index)),
                    "not in baseline": list(timed.index.difference(base.index)),
                    "different clock": list(shared[clocks_differ]),
                }
            )
        for kind in WARNING_KINDS:
            if found.get(kind):
                warning = {"run_set": (session, image), "kind": kind, "items": sorted(found[kind])}
                if kind == "machine":
                    warning["baseline_items"] = base_machines
                warnings.append(warning)
    return warnings
