"""Command line: import runs into sessions, list them, rebuild derived data, and serve the dashboard.

``list``, ``sessions`` and ``serve`` read the benchmark database too when DASHBOARD_DB_NAME is set (see
``catalog_db`` for the DASHBOARD_DB_* variables).
"""

from __future__ import annotations

import argparse
from pathlib import Path

from mantidprofiler_dashboard import __version__

DEFAULT_RUNS_DIR = Path("runs")


def _import(args) -> int:
    from mantidprofiler_dashboard.ingest import import_run
    from mantidprofiler_dashboard.io.bundle import read_meta

    if args.run_id is not None and len(args.sources) > 1:
        print("--run-id names one run folder: give exactly one source")
        return 2
    failed = 0
    for source in args.sources:
        try:
            run_dir = import_run(
                Path(source),
                args.runs_dir,
                session=args.session,
                session_label=args.session_label,
                cpu_path=args.cpu,
                disk_path=args.disk,
                label=args.label,
                script=args.script,
                host=args.host,
                tags=args.tag,
                disk_unit=args.disk_unit,
                nthreads=args.nthreads,
                copy_raw=args.copy_raw,
                run_id=args.run_id,
            )
        except Exception as error:  # noqa: BLE001 - one bad run must not stop the others
            print(f"skipped {source}: {type(error).__name__}: {error}")
            failed += 1
            continue
        meta = read_meta(run_dir)
        print(
            f"imported {run_dir.parent.name}/{meta['run_id']}: {meta['n_records']} records, {meta['duration_s']:.1f} s"
        )
        for warning in meta.get("warnings", []):
            print(f"  warning: {warning}")
    return 1 if failed else 0


def _store(args):
    """The runs folder, with the database from DASHBOARD_DB_* if it is set."""
    from mantidprofiler_dashboard.catalog_db import DatabaseCatalog, DatabaseSettings
    from mantidprofiler_dashboard.store import RunStore

    settings = DatabaseSettings.from_env()
    return RunStore(args.runs_dir, DatabaseCatalog(settings) if settings else None)


def _list(args) -> None:
    catalog = _store(args).catalog(args.session)
    if catalog.empty:
        print(f"no runs in {args.runs_dir}" + (f" session {args.session}" if args.session else ""))
        return
    columns = ["session", "run_id", "label", "duration_s", "nthreads", "n_records", "fill_factor", "tags"]
    print(catalog[columns].to_string(index=False, float_format=lambda v: f"{v:.3g}"))


def _sessions(args) -> None:
    sessions = _store(args).sessions()
    if not sessions:
        print(f"no sessions in {args.runs_dir}")
        return
    for s in sessions:
        print(f"{s['session_id']}  {s['n_runs']:4d} run(s)  {s.get('created_utc') or '':25s}  {s['label']}")


def _reindex(args) -> None:
    from mantidprofiler_dashboard.ingest import reindex

    rebuilt = reindex(args.runs_dir, force=args.force)
    print(f"rebuilt {len(rebuilt)} run(s)" + (": " + ", ".join(rebuilt) if rebuilt else ""))


def _transform(args) -> int:
    """Import every run collected in the database and not yet on disk, once."""
    from mantidprofiler_dashboard.catalog_db import DatabaseCatalog, DatabaseSettings
    from mantidprofiler_dashboard.transform import FAILED, pending_runs, transform_run

    settings = DatabaseSettings.from_env()
    if settings is None:
        print("transform needs the benchmark database: set DASHBOARD_DB_NAME (and _HOST, _USER, _PASSWORD)")
        return 2
    collected = DatabaseCatalog(settings).collected_runs().to_dict("records")
    pending = pending_runs(collected, args.runs_dir)
    print(f"database {settings.dbname} on {settings.host}: {len(collected)} runs collected, {len(pending)} to import")
    failed = 0
    for run in pending:
        batch_id, run_id = run["batch_id"], run["run_id"]
        outcome = transform_run(Path(run["profiler_directory"]), args.runs_dir, batch_id, run_id)
        print(f"  {batch_id}/{run_id}: {outcome}" + (f", see {batch_id}/{run_id}.failed" if outcome == FAILED else ""))
        failed += outcome == FAILED
    return 1 if failed else 0


def _serve(args) -> None:
    from mantidprofiler_dashboard.app import create_app
    from mantidprofiler_dashboard.catalog_db import DatabaseSettings

    create_app(args.runs_dir, DatabaseSettings.from_env()).run(host=args.host, port=args.port, debug=args.debug)


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog="mantidprofiler-dashboard", description=__doc__)
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    parser.add_argument("--runs-dir", type=Path, default=DEFAULT_RUNS_DIR, help="folder of sessions of runs")
    # --runs-dir is also accepted after the subcommand; SUPPRESS keeps the value given before it otherwise
    after = argparse.ArgumentParser(add_help=False)
    after.add_argument("--runs-dir", type=Path, default=argparse.SUPPRESS, help="folder of sessions of runs")
    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser("import", parents=[after], help="import raw files of one or more profiled runs")
    p.add_argument(
        "sources", nargs="+", help="timings file (algotimeregister.out) or a folder with the default file names"
    )
    p.add_argument("--cpu", type=Path, help="CPU log, if not next to the timings file as mantidprofile.txt")
    p.add_argument("--disk", type=Path, help="disk log, if not next to the timings file as mantiddisk.txt")
    p.add_argument(
        "--session",
        help="session to import into (default: the batch folder the run folder is in, e.g. 20261127T124329)",
    )
    p.add_argument("--session-label", help="name of the session shown in the dashboard (default: its id)")
    p.add_argument("--label", help="name of the run shown in the dashboard (default: the folder name)")
    p.add_argument("--script", help="script that was profiled")
    p.add_argument("--host", help="machine the run was recorded on")
    p.add_argument("--tag", action="append", default=[], help="tag for filtering (repeatable)")
    p.add_argument(
        "--disk-unit",
        choices=["Gbps", "GBps"],
        help="unit of the disk log, GBps if recorded --bytes (default: run_meta.json, else Gbps)",
    )
    p.add_argument(
        "--nthreads",
        type=int,
        help="CPUs available to the run (default: run_meta.json, else MAX_THREAD from the timings header)",
    )
    p.add_argument("--copy-raw", action="store_true", help="keep a copy of the raw files in the bundle")
    p.add_argument(
        "--run-id",
        help="name the run folder exactly this (the database's run_id); one source only; "
        "refused if the folder already exists",
    )
    p.set_defaults(func=_import)

    p = sub.add_parser("list", parents=[after], help="list imported runs")
    p.add_argument("--session", help="only the runs of this session")
    p.set_defaults(func=_list)

    p = sub.add_parser("sessions", parents=[after], help="list sessions, newest first")
    p.set_defaults(func=_sessions)

    p = sub.add_parser(
        "reindex", parents=[after], help="rebuild derived data (call tree, stats) after an analysis change"
    )
    p.add_argument("--force", action="store_true", help="rebuild every run, not only outdated ones")
    p.set_defaults(func=_reindex)

    p = sub.add_parser(
        "transform", parents=[after], help="turn finished benchmark runs' raw files into run bundles (database needed)"
    )
    p.set_defaults(func=_transform)

    p = sub.add_parser("serve", parents=[after], help="start the dashboard")
    p.add_argument("--host", default="127.0.0.1", help="address to listen on (0.0.0.0: every network)")
    p.add_argument("--port", type=int, default=8050, help="port to listen on")
    p.add_argument("--debug", action="store_true", help="Dash debug mode: reloads on code changes, shows errors")
    p.set_defaults(func=_serve)

    args = parser.parse_args(argv)
    return args.func(args) or 0


if __name__ == "__main__":
    raise SystemExit(main())
