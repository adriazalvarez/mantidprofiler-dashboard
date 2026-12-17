# Mantid profiler dashboard: user guide

The dashboard shows where Mantid scripts and system tests spend their time. You record runs with
[mantidprofiler](https://github.com/mantidproject/mantid-profiler), import them, and browse them in
your web browser.

## 1. Command line

### Install

```bash
pixi install
```

This also installs Mantid and mantidprofiler. Run every command below through `pixi run`.

### Record runs

`scripts/profile_runs.py` runs each target in its own process under mantidprofiler. A target is a
Python script, a system test module (all its test classes) or one test class:

```bash
pixi run python scripts/profile_runs.py --mantid-src ~/mantid reduce.py ISIS_PowderHRPDTest.FocusTest
```

| Option | Meaning |
|---|---|
| `--mantid-src PATH` | Mantid source checkout, for system tests. Defaults to `$MANTID_SRC`. |
| `-f FILE` | Read targets from a file, one per line. |
| `-o DIR` | Output folder (default `runs_raw`). |
| `-n N` | Record each target N times. |
| `--interval S` | Sampling interval in seconds. |
| `--session-label NAME` | Name of the session in the dashboard. |

Each call writes one batch folder, `runs_raw/<timestamp>/`, with one folder per run. A batch becomes
one **session** in the dashboard. System tests run without their validation step.

To record with mantidprofiler directly, set `performancelog.write = On` in
`~/.mantid/Mantid.user.properties` and keep the raw files:

```bash
python reduce.py & mantidprofiler $! --noclean --mintime 0
```

### Import runs

```bash
pixi run mantidprofiler-dashboard import runs_raw/20261119T144026/*
```

Each argument is a run folder or an `algotimeregister.out` file. Runs go into the session of their
batch folder, unless you give `--session`.

| Option | Meaning |
|---|---|
| `--session NAME` | Session to import into. |
| `--session-label NAME` | Name of the session in the dashboard. |
| `--label NAME` | Name of the run in the dashboard. |
| `--tag TAG` | Tag to filter on (repeatable). |
| `--script`, `--host` | Which script was profiled, and where. |
| `--nthreads N` | CPUs available to the run (`profile_runs.py` records it). |
| `--disk-unit GBps` | If mantidprofiler ran with `--bytes`. |
| `--cpu FILE`, `--disk FILE` | CPU and disk logs kept elsewhere. |
| `--copy-raw` | Keep a copy of the raw files. |

### Start the dashboard

```bash
pixi run serve
```

Open <http://127.0.0.1:8050>. Stop it with Ctrl+C.

### Other commands

```bash
pixi run mantidprofiler-dashboard sessions                # sessions, newest first
pixi run mantidprofiler-dashboard list --session SESSION  # runs of a session
pixi run mantidprofiler-dashboard reindex                 # update runs imported with an older version
```

Runs are kept in `./runs`. Use `--runs-dir` for another folder.

## 2. The dashboard

![Dashboard overview](img/overview.png)

- **Runs** (left): pick a session, then select runs in the table. Click a header to sort, and type
  under it to filter. **Rescan** loads new runs.
- **Run details** (top right): the run you last clicked.
- **Figures** (bottom right): the selected runs. Time ranking, Time summary and Bottlenecks merge
  them; the Timeline shows one.

**Time window (s)** limits the figures to part of each run, in seconds from its start. Leave a box
empty for no limit.

### Time ranking

![Time ranking](img/ranking.png)

Which algorithms take the most time. Each bar is split by run; the red line is the cumulative share.

### Time summary

![Time summary](img/bubbles.png)

Slow algorithms against frequently called ones: calls (x) against mean time per call (y), with bubble
area for self time.

### Bottlenecks

![Bottlenecks](img/bottlenecks.png)

Algorithms that leave the CPUs idle: self time (x) against CPU use (y), with colour for disk
throughput. Look first at the bottom right.

### Timeline

![Timeline](img/timeline.png)

One run, chosen in the **Run** dropdown: CPU, memory and disk over time, above every algorithm call
in rows by thread and depth. Hover a bar for its details.

### Benchmark runs

With the benchmark database, sessions are benchmark batches and runs are named
`<script> · <image> · repeat <n>`. Extra columns show each run's image, repeat and status. Runs
without a profile are greyed out and can't be selected. To merge the repeats of one script on one
image, filter the **Group** column and tick the box at the top of the table.

## 3. Compare batches

![Compare batches](img/compare.png)

The **Compare batches** tab compares the same scripts across batches, for example the same tests on
two Mantid versions.

- **Batches** (top left): one row per batch and image. Select two or more by click, Ctrl+click or drag.
- **Scripts** (bottom left): each script's change against the baseline. The figures use the selected
  rows. Grey rows have nothing to compare with.
- **Baseline**: the batch the others are compared with.
- **Average repeats**: untick to count each repeat on its own.

Error bars show the range of a script's repeats.

| Figure | Shows |
|---|---|
| Overall change | Time saved per script (top) and over all shared scripts (bottom). Faster is up. |
| Time in seconds | Each script's time, stacked to the batch total. |
| CPU work and total time | Summed time and CPU work against the baseline's. |
| Peak memory | Largest memory use of each script. Profiled runs only. |
| Repeat health | How far each script's repeats disagree. Above 10% is suspect. |

Warnings under the figure:

| Warning | Meaning |
|---|---|
| DifferentCPUCounts | Ran with a different number of CPUs than the baseline. |
| FailedRepeats | Some repeats failed. Only the successful ones count. |
| MissingScripts, ScriptsNotInBaseline | Scripts in only one of the two batches. Left out. |
| DifferentClocks | Profiled on one side only, so timed differently. Left out. |

Runs imported before version 0.4.0 have no peak memory until you run `reindex`.

## 4. Files

`profile_runs.py` writes `runs_raw/<timestamp>/<label>/`:

| File | Contains |
|---|---|
| `algotimeregister.out` | Every algorithm call (from Mantid). |
| `mantidprofile.txt` | CPU and memory samples (from mantidprofiler). |
| `mantiddisk.txt` | Disk read and write rates (from mantidprofiler). |
| `run_meta.json` | Label, host, Mantid version, CPUs available. |
| `child.log` | The run's output. Look here when a run fails. |

`import` writes `runs/<session>/<run id>/`:

| File | Contains |
|---|---|
| `meta.json` | The run's description and totals. |
| `algorithms.parquet` | One row per algorithm call. |
| `cpu.parquet`, `disk.parquet` | The samples. |
| `stats.parquet` | One row per algorithm, used by the merged figures. |

Times are in seconds from the start of the run.
