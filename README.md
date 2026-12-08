# mantidprofiler-dashboard

A web dashboard to browse, merge and compare Mantid runs recorded with
[mantidprofiler](https://github.com/mantidproject/mantid-profiler). See the
[user guide](guide/USER_GUIDE.md).

## Quick start

```bash
pixi install
pixi run python scripts/profile_runs.py reduce.py               # record: runs_raw/<timestamp>/
pixi run mantidprofiler-dashboard import runs_raw/<timestamp>/*  # import: runs/
pixi run serve                                                  # browse: http://127.0.0.1:8050
```

## Benchmark database (optional)

With `DASHBOARD_DB_NAME` set, the dashboard lists the batches and runs of the benchmark service's
database, and reads their profiles from the runs folder. It needs the `db` extra
(`pip install ".[db]"`; the pixi environment has it).

| Variable | Default |
|---|---|
| `DASHBOARD_DB_NAME` | unset: no database |
| `DASHBOARD_DB_HOST` | `127.0.0.1` |
| `DASHBOARD_DB_PORT` | `5432` |
| `DASHBOARD_DB_USER` | `dashboard_reader` |
| `DASHBOARD_DB_PASSWORD` | empty |

## Running under gunicorn

```bash
pip install ".[db]" gunicorn
DASHBOARD_RUNS_DIR=/data/runs gunicorn --bind 0.0.0.0:8050 --workers 1 --threads 4 \
    mantidprofiler_dashboard.wsgi:server
```

Keep one worker: runs are cached in its memory.

## Development

```bash
pixi run test
pixi run pre-commit run --all-files
```

## Known limitations

- CPU and disk are measured for the whole process, so algorithms running at the same time on
  different threads are each credited with all of it.
- Disk samples are about 0.05 s apart, so very short algorithms can be credited with their
  neighbours' I/O.
- Runs with around 10⁵ calls draw slowly in the timeline; use "Hide algorithms shorter than".
