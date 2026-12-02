# mantidprofiler-dashboard

A web dashboard to browse, merge and compare runs recorded with
[mantidprofiler](https://github.com/mantidproject/mantid-profiler). You pick runs from a table. Each
figure either merges the selected runs or shows one of them.

New users should start with the [user guide](guide/USER_GUIDE.md): recording and importing runs,
the dashboard and its figures, and the files a run produces.

## Quick start

```bash
pixi install

# 1. record runs with mantidprofiler, keeping the raw files (--noclean)
#    (needs performancelog.write = On in ~/.mantid/Mantid.user.properties)
python reduce.py & mantidprofiler $! --noclean --mintime 0

# 2. import them into a session: a folder with the default file names, or the timings file plus --cpu/--disk
pixi run mantidprofiler-dashboard import path/to/run_folder --session reduce-tests --label reduce-v1 --script reduce.py

# 3. browse
pixi run mantidprofiler-dashboard serve        # http://127.0.0.1:8050
```

Every run belongs to a **session**: a set of runs recorded together, such as one
`scripts/profile_runs.py` batch, or later one benchmark batch on a Mantid image. A run folder
recorded by `profile_runs.py` goes into a session named after its batch folder (for example
`20261127T124329`), which also supplies the session's `session.json`. `--session` picks another
session and `--session-label` names it. The dashboard shows one session at a time.

Runs are kept in `./runs` by default. To use another folder, pass `--runs-dir` before the command:
`mantidprofiler-dashboard --runs-dir path/to/runs serve`. The other commands are `sessions`,
`list [--session S]`, and `reindex`, which rebuilds derived data (call tree, stats) after an analysis change.

### Import options worth knowing

- `--nthreads N`: the number of CPUs available to the run, shown as "CPUs available". It is the
  capacity that CPU utilisation and the fill factor are measured against, not the number of threads
  Mantid used. `scripts/profile_runs.py` records it in `run_meta.json` (the CPUs the process may run
  on), which the importer uses. Failing that, it comes from `MAX_THREAD` in the timings header, which
  Mantid takes from the thread that logged the first algorithm. That can be a startup thread with a
  lower limit, so the header is often wrong. The importer warns when the peak CPU, averaged over 0.1 s, is clearly more
  than the count allows: by over 5% for a count from the header, over 25% for one that was given, since
  the CPU monitor can overshoot a little. You can also fix the count later: edit `nthreads` in
  `meta.json`, then run `reindex --force`, which also redoes the warning.
- `--disk-unit GBps`: use this if the run was recorded with `mantidprofiler --bytes`. The disk log
  doesn't record its unit.
- `--copy-raw`: keep the original files inside the bundle.
- A `run_meta.json` next to the raw files can supply `script`, `host`, `mantid_version`, `tags`,
  `nthreads`, `label` and `notes`.

## Design

```
src/mantidprofiler_dashboard/
  io/raw.py        parsers for the three raw formats (the contract with Mantid and mantidprofiler)
  io/bundle.py     sessions and run bundles on disk
  ingest.py        raw files -> bundle in a session; reindex
  analysis/        pure functions on DataFrames: call tree, self intervals, stats, merge
  store.py         sessions and runs on disk (RunStore), the runs and time window a figure uses (Selection)
  figures/         figure registry and one module per figure
  app/             Dash app, generated from the registry
  cli.py           import / sessions / list / reindex / serve
```

**Sessions and run bundles.** The runs folder holds one folder per session, `<runs>/<session>/`,
with a `session.json` (label, creation time, host, and later commit and runner image) and one folder
per run. Each run is a folder: `meta.json` and Parquet tables (`algorithms`, `cpu`, `disk`,
`stats`). A run is known by its key, `<session>/<run_id>`. All times are seconds from the run start.
The catalog only reads `meta.json`. The tables are loaded when a figure needs them.

**Merging.** `stats.parquet` holds one row per algorithm. Every column can be summed (or is a
min/max): calls, total and self time, CPU core-seconds and capacity, memory and disk integrals over
self time. Merging a selection is a `groupby` with the rules in `analysis.stats.AGGREGATIONS`.
Ratios (utilisation, mean time per call, disk rate) are calculated only afterwards, from the sums.
This makes merges exact, with no averages of averages, and correct across machines with different
thread counts.

**Self time and attribution.** Self time is the algorithm's interval minus the union of its
children's intervals, so it is never negative. CPU and disk samples are averages over the interval
since the previous sample, so they are integrated as steps.

**Call tree.** A record is nested under the innermost record on the same thread that contains it in
time. Children that Mantid runs on worker threads get the parent whose parallel loop they ran in, worked
out from the timings. Exact nesting would need Mantid to record each algorithm's parent.

### Adding a figure

Create `figures/my_figure.py`:

```python
from mantidprofiler_dashboard.figures.registry import Param, register

@register("my_figure", "My figure", scope="multi",  # or "single": one run at a time
          params=(Param("top_n", "Top algorithms", "int", 20),))
def my_figure(selection, top_n):
    merged = selection.merged        # one row per algorithm over the selected runs
    ...
    return fig                       # a plotly go.Figure
```

Then import it in `figures/__init__.py`. The tab and its controls appear in the dashboard without
any change to the app.

## Known limitations

- **Disk resolution:** disk samples are about 0.05 s apart, so algorithms shorter than that can be
  credited with I/O from their neighbours.
- **Concurrent algorithms:** CPU and disk are measured per process. When algorithms overlap on
  different threads, each is credited with the whole process's usage.
- **Timeline size:** the timeline draws one bar per algorithm call in a single trace. Very large runs
  (around 10⁵ calls) will be slow to draw; use "Hide algorithms shorter than".
