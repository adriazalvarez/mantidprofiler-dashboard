# Mantid profiler dashboard: user guide

The dashboard shows where Mantid scripts and system tests spend their time. You record runs with
[mantidprofiler](https://github.com/mantidproject/mantid-profiler), import them, and browse them in
your web browser.

It is a local web app written in Python. [Dash](https://dash.plotly.com/) serves the page,
[Plotly](https://plotly.com/python/) draws the plots and AG Grid shows the runs table. Imported runs
are saved as plain files in a folder (`runs/` by default). There is no database or account.

## 1. Command line

### Install

```bash
pixi install
```

This also installs Mantid and mantidprofiler. Every command below runs inside that environment
through `pixi run`.

### Record runs

`scripts/profile_runs.py` runs each target in its own process under mantidprofiler, and keeps the
files the dashboard needs. A target can be a Python script, a system test module (all its test
classes) or one test class:

```bash
pixi run python scripts/profile_runs.py --mantid-src ~/mantid reduce.py ISIS_PowderHRPDTest ISIS_PowderHRPDTest.FocusTest
```

| Option | Meaning |
|---|---|
| `--mantid-src PATH` | Mantid source checkout. Needed for system tests. Defaults to `$MANTID_SRC`. |
| `-f FILE` | Read targets from a file, one per line (`#` starts a comment). |
| `-o DIR` | Output folder (default `runs_raw`). |
| `-n N` | Record each target N times. The runs are labelled `name_1`, `name_2`, … |
| `--interval S` | Sampling interval in seconds. By default CPU and memory are sampled as fast as possible, and disk every 0.05 s, which is also the shortest disk interval. |
| `--session-label NAME` | Name of this batch's session in the dashboard (default: its timestamp). |

For system tests, only the test's work is run. Its validation step is skipped. Each call writes one
batch folder, `runs_raw/<timestamp>/`, with one subfolder per run. A run that fails is still kept
and gets the tag `failed`.

A batch becomes one **session** in the dashboard: a set of runs recorded together, which you browse
together.

<details>
<summary>Recording with mantidprofiler directly</summary>

Set `performancelog.write = On` in `~/.mantid/Mantid.user.properties`, then:

```bash
python reduce.py & mantidprofiler $! --noclean --mintime 0
```

`--noclean` keeps the raw files, which is what the importer reads.
</details>

### Import runs

```bash
pixi run mantidprofiler-dashboard import runs_raw/20261119T144026/*
```

Each argument is a run folder or an `algotimeregister.out` file. The command prints a summary for
each run and any warnings (for example, a CPU count that looks wrong). A run that can't be imported,
such as a failed run with no `algotimeregister.out`, is skipped with the reason, and the others are
still imported.

Every run goes into a session. By default that's the batch it was recorded in, named after the batch
folder (`20261119T144026` above). Use `--session` to put runs somewhere else, for example to
collect runs from several batches into one session.

| Option | Meaning |
|---|---|
| `--session NAME` | Session to import into (default: the batch folder). It is created if it doesn't exist. |
| `--session-label NAME` | Name of the session shown in the dashboard. |
| `--label NAME` | Name of the run shown in the dashboard (default: the folder name). |
| `--tag TAG` | Tag to filter on. Repeat it to add more than one. |
| `--script`, `--host` | Record which script was profiled, and on which machine. |
| `--nthreads N` | CPUs available to the run. Runs recorded with `profile_runs.py` already include it. |
| `--disk-unit GBps` | Use this if mantidprofiler was run with `--bytes`. |
| `--cpu FILE`, `--disk FILE` | CPU and disk logs that are not next to the timings file. |
| `--copy-raw` | Keep a copy of the raw files with the imported run. |

### Start the dashboard

```bash
pixi run mantidprofiler-dashboard serve          # or simply: pixi run serve
```

Open <http://127.0.0.1:8050>. Use `--port` to pick another port, or `--host 0.0.0.0` to let other
machines connect. The server keeps running until you press Ctrl+C.

### Other commands

```bash
pixi run mantidprofiler-dashboard sessions                  # sessions, newest first
pixi run mantidprofiler-dashboard list --session SESSION    # runs of one session (all without --session)
pixi run mantidprofiler-dashboard reindex                   # update runs imported with an older version
```

Runs are read from `./runs` by default. To use another folder, add `--runs-dir`, before or after the
command: `mantidprofiler-dashboard serve --runs-dir /data/runs`.

## 2. The dashboard

![Dashboard overview](img/overview.png)

The page has three areas:

- **Runs** (left): the runs of one session, one row each.
- **Run details** (top right): facts about the run you last clicked.
- **Figures** (bottom right): plots of the runs selected in the table.

### Runs table

- The **Session** dropdown above the table picks the session to show. It opens on the newest one,
  and lists each session with its number of runs and date.
- Click a column header to sort. Type in the box under a header to filter, for example by tag or
  script.
- Drag column edges to resize them, or drag headers to reorder them.
- **Rescan folder** loads newly imported runs and sessions without restarting the server.

### Selecting runs

Clicking a run also shows its details: script, start time, duration, CPUs available, number of
algorithms and records, fill factor, Mantid version, host, which logs were recorded, plus its tags
and any import warnings.

The figures update as soon as the selection changes. Three of them **merge** the selected runs:
each algorithm's times are added up over all selected runs. The timeline shows **one** run at a
time.

### Time window

**Time window (s)**, above each figure's controls, limits the figures to part of each run. *From*
and *to* are seconds from the run's start; leave a box empty for no limit. It stays set when you
change tabs.

- Time ranking, Time summary and Bottlenecks only count what happens inside the window. A call that
  crosses a boundary counts with the part of its time that is inside. The fill factor line in
  Bottlenecks is also for the window.
- The timeline opens on the window. Double-click it to see the whole run.
- The runs table and run details still describe whole runs.

For example, *from* `1.1` leaves out the first second or so of every run, when Python and Mantid
start up and no algorithm has run yet.

### Figures

#### Time ranking

![Time ranking](img/ranking.png)

**Use it to see which algorithms take the most time.** Bars show the top algorithms by self time
or total time, with each bar split into one colour per run. The red line is the cumulative share:
how much of the selection's time the algorithms down to that row account for.


#### Time summary

![Time summary](img/bubbles.png)

**Use it to tell slow algorithms apart from frequently called ones.** There is one bubble per
algorithm. The x axis is the number of calls, the y axis is the mean time per call, and the bubble
area is self time. Bubbles high up are slow per call. Bubbles far to the right are called often.


#### Bottlenecks

![Bottlenecks](img/bottlenecks.png)

**Use it to find algorithms that leave the CPUs idle.** There is one marker per algorithm. The x
axis is self time and the y axis is how much of the available CPU it used meanwhile. Marker size is
the number of calls, and colour is disk throughput. The dashed line is the fill factor of the whole
selection. Look first at the **bottom right**: long-running and poorly parallelised. A bright colour
there suggests the algorithm is waiting on disk.


#### Timeline

![Timeline](img/timeline.png)

**Use it to see what happened during one run.** Choose the run in the **Run** dropdown, which lists
the runs currently selected.

- **Top:** CPU use (left axis, 100% = one core) and the number of active threads, scaled the
  same way. RAM is on the right axis. The grey band shows the CPUs available to the run.
- **Middle:** disk read and write rates.
- **Bottom:** every algorithm call as a bar. Rows are `T<thread> · <depth>`: depth 0 is a top-level
  call, and depth 1 is a child algorithm running inside it. A child that runs on another thread is
  drawn on that thread, at the depth below its parent. Hover a bar for its duration, self time and
  parent. Calls of the same algorithm are numbered in the order they started.


## 3. Files

### Recorded runs (`runs_raw/`)

`profile_runs.py` writes one folder per run, `runs_raw/<batch timestamp>/<label>/`. The label is the
script or test class name, or `Module.Class` when two test classes share a name. The first three
files are mantidprofiler's own output. You can open them all in a text editor.

| File | Written by | Contains |
|---|---|---|
| `algotimeregister.out` | Mantid | One line per algorithm call: thread, algorithm name, start and end time (ns). |
| `mantidprofile.txt` | mantidprofiler | One line per sample: CPU %, memory (RSS and virtual, MB), CPU time of each thread. |
| `mantiddisk.txt` | mantidprofiler | One line per sample: disk read and write rates. |
| `run_meta.json` | `profile_runs.py` | Run description: label, target, host, Mantid version, CPUs available, exit code, tags. |
| `child.log` | the target | Everything the script or test printed. Look here when a run fails. |

`import` reads the first four files. `child.log` is never imported. The batch folder itself also
holds a `session.json` describing the batch: start time, host, targets, repeats and label. `import`
copies it into the session.

### Imported runs (`runs/`)

`runs/` holds one folder per session, and each session one folder per run:

```
runs/
  20261127T124329/                   a session
    session.json                     label, creation time, host, targets …
    20261127T124329_CreateCalTest/   a run
    …
```

`import` turns each recorded run into a folder `runs/<session>/<run id>/`. The run id is the start
time in UTC followed by the label, for example `20261119T144026_FocusTest`. If that folder already
exists, `-2`, `-3`, … is added to the end, so importing the same run twice into a session gives two
separate runs. The run details panel shows a run as `<session>/<run id>`.

| File | Contains | Used for |
|---|---|---|
| `meta.json` | Everything about the run except the measurements (see below). | Runs table, run details, fill factor. |
| `algorithms.parquet` | One row per algorithm call: thread, name, start, end, parent call, depth. | Timeline (bottom). |
| `cpu.parquet` | One row per sample: CPU %, memory, active and total threads. | Timeline (top). |
| `disk.parquet` | One row per sample: read and write rates in GB/s. | Timeline (middle). |
| `stats.parquet` | One row per algorithm: calls, total and self time, shortest and longest call, CPU, memory and disk used during self time. | Time ranking, Time summary, Bottlenecks. |
| `raw/` | Copies of the recorded files. Only made with `--copy-raw`. | Nothing; kept for reference. |

Times are in seconds from the start of the run. `cpu.parquet` and `disk.parquet` are missing if
the run had no CPU or disk log. `stats.parquet` is computed from the other three tables at import
time, and `reindex` rebuilds it, along with the parents and depths in `algorithms.parquet`.

### Worked example

This is a 9.2 s run of `scripts/profiler_tester.py`, whose dummy algorithms have known costs:
each one that computes keeps one CPU busy for 0.5 s, `DummyWrite` writes 64 MiB, `DummyMemory`
holds 256 MiB, and `DummyParallel` computes on four threads at once.

**`meta.json`** (some fields):

```json
{
  "run_id": "20261201T164419_dummy_script",
  "label": "dummy_script",
  "start_utc": "2026-12-01T16:44:19+00:00",
  "duration_s": 9.198,
  "nthreads": 14,
  "n_records": 19,
  "n_algorithms": 11,
  "cpu_core_s": 7.290,
  "capacity_core_s": 128.768,
  "mantid_version": "7.0.0",
  "host": "hidden",
  "tags": ["dummy"],
  "warnings": []
}
```

- `capacity_core_s` is `duration_s × nthreads` = 9.198 × 14 = 128.8 core-seconds: what 14 CPUs
  could have done in that time.
- The fill factor in the runs table is `cpu_core_s / capacity_core_s` = 7.29 / 128.8 = 5.7%.
- `n_records` counts calls (19), `n_algorithms` distinct names (11).

**`algorithms.parquet`** (8 of 19 rows, by start):

| record_id | thread_id | name | start | end | parent | depth |
|---|---|---|---|---|---|---|
| 6 | …671296 | DummyParent | 2.355 | 4.357 | -1 | 0 |
| 2 | …235456 | DummyBackground | 2.555 | 3.056 | -1 | 0 |
| 4 | …671296 | DummyChild | 2.856 | 3.857 | 6 | 1 |
| 3 | …671296 | DummyGrandchild | 3.356 | 3.857 | 4 | 2 |
| 5 | …671296 | dummyTimer | 3.857 | 4.357 | 6 | 1 |
| 17 | …671296 | DummyParallel | 6.565 | 7.758 | -1 | 0 |
| 9 | …671296 | DummyWorker | 6.566 | 6.967 | 17 | 1 |
| 10 | …235456 | DummyWorker | 6.566 | 7.027 | 17 | 1 |

- `parent` is the `record_id` of the call it ran in, and -1 for a top-level call. `depth` counts
  the levels above it.
- `DummyBackground` runs during `DummyParent`, but on another thread and not as its child, so it
  stays at the top level.
- `DummyWorker` 10 runs on another thread too, but as part of `DummyParallel`'s parallel loop, so it
  gets `DummyParallel` (17) as its parent.

**`cpu.parquet`** (as `DummyParallel` starts, 2,328 rows in all):

| t | cpu_percent | rss_mb | vms_mb | active_threads | total_threads |
|---|---|---|---|---|---|
| 6.562 | 0.0 | 90.5 | 2201.6 | 0 | 14 |
| 6.566 | 0.0 | 90.8 | 2345.7 | 3 | 17 |
| 6.571 | 423.1 | 90.9 | 2345.7 | 0 | 17 |
| 6.575 | 259.4 | 90.9 | 2345.7 | 0 | 17 |
| 6.579 | 266.2 | 90.9 | 2345.7 | 4 | 17 |
| 6.582 | 522.8 | 90.9 | 2345.7 | 0 | 17 |

- `cpu_percent` is the average since the previous row, with 100 = one core busy. The system counts
  CPU time in steps of 10 ms and rows are about 4 ms apart, so single rows jump between about 260 and
  520. Over the whole of `DummyParallel` (6.565 to 7.758 s) they average 339%: 4.04 core-seconds,
  which is what the four threads computed.
- Three threads start at 6.566 s, so `total_threads` goes from 14 to 17. `active_threads`, the
  threads whose CPU time changed since the previous row, is just as jumpy as `cpu_percent`.
- `rss_mb` is the memory in use, in MiB. While `DummyMemory` holds its 256 MiB it reads 346.3,
  against 90.3 just before.

**`disk.parquet`** (during the first `DummyWrite`, 153 rows in all):

| t | read_gbps | write_gbps | read_storage_gbps | write_storage_gbps |
|---|---|---|---|---|
| 0.653 | 0.0 | 0.0000 | 0.0 | 0.0000 |
| 0.710 | 0.0 | 0.1462 | 0.0 | 0.1463 |
| 0.768 | 0.0 | 0.1435 | 0.0 | 0.1435 |
| … | | | | |
| 1.139 | 0.0 | 0.1390 | 0.0 | 0.1389 |
| 1.197 | 0.0 | 0.0000 | 0.0 | 0.0001 |

- Each rate is the average since the previous row, in GB/s. Rows are about 0.06 s apart, so the
  row at 0.710 s stands for 0.1462 × (0.710 − 0.653) = 8.4 MB.
- Added up over `DummyWrite` (0.664 to 1.166 s), they give 0.0654 GB, against 0.0671 GB (64 MiB)
  really written. The small difference is at the edges: a row straddling the start or end of a call
  is split by time, not by when the bytes were written.
- `read_gbps` and `write_gbps` count everything the run read or wrote. The `_storage_` columns count
  only what reached the disk itself, so reading a file the system already holds in memory shows in
  the first but not the second.

**`stats.parquet`** (6 of 11 rows, some columns):

| algorithm | calls | total_s | self_s | cpu_observed_s | cpu_core_s | capacity_core_s | rss_mb_s | disk_write_gb |
|---|---|---|---|---|---|---|---|---|
| DummyParent | 1 | 2.002 | 0.501 | 0.501 | 0.500 | 7.012 | 45.1 | 0.000 |
| DummyChild | 1 | 1.001 | 0.500 | 0.500 | 0.500 | 7.005 | 45.1 | 0.000 |
| DummyGrandchild | 1 | 0.501 | 0.501 | 0.501 | 0.500 | 7.007 | 45.2 | 0.000 |
| DummyWrite | 2 | 1.014 | 1.014 | 1.014 | 0.050 | 14.197 | 91.9 | 0.131 |
| DummyMemory | 1 | 0.607 | 0.607 | 0.607 | 0.107 | 8.499 | 194.9 | 0.000 |
| DummyWorker | 8 | 4.045 | 4.045 | 4.045 | 14.951 | 56.630 | 367.9 | 0.000 |

- `self_s` is time in the call minus time in its children. `DummyChild` lasted 1.001 s, of which
  0.501 s was `DummyGrandchild`, so its self time is 0.500 s. `DummyParent`'s 2.002 s also contains
  `DummyChild` and `dummyTimer`.
- CPU, memory and disk are added up over self time only. `cpu_observed_s` is the self time covered
  by CPU samples, and `capacity_core_s` is that × 14.
- The figures divide these sums: `DummyGrandchild` used 0.500 / 7.007 = 7.1% of the CPUs available
  (one of 14), and `DummyMemory` held 194.9 / 0.607 = 321 MiB on average while it ran.
- **Concurrent calls each get all of the process's CPU.** The eight `DummyWorker` calls ran four at
  a time, so their 14.95 core-seconds count the same CPU about four times: the real figure is 4.04.
  For the same reason `DummyBackground`, which only sleeps, is credited 0.50 core-seconds: it ran
  while `DummyParent` and then `DummyChild` were computing.
