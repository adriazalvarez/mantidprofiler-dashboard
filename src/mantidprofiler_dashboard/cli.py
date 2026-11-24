"""Command line: import runs, list them, rebuild derived data, and serve the dashboard."""

from __future__ import annotations

import argparse
from pathlib import Path

from mantidprofiler_dashboard import __version__

DEFAULT_RUNS_DIR = Path("runs")


def _import(args) -> None:
    from mantidprofiler_dashboard.ingest import import_run
    from mantidprofiler_dashboard.io.bundle import read_meta

    for source in args.sources:
        run_dir = import_run(
            Path(source),
            args.runs_dir,
            cpu_path=args.cpu,
            disk_path=args.disk,
            label=args.label,
            script=args.script,
            host=args.host,
            tags=args.tag,
            disk_unit=args.disk_unit,
            nthreads=args.nthreads,
            copy_raw=args.copy_raw,
        )
        meta = read_meta(run_dir)
        print(f"imported {meta['run_id']}: {meta['n_records']} records, {meta['duration_s']:.1f} s")
        for warning in meta.get("warnings", []):
            print(f"  warning: {warning}")


def _list(args) -> None:
    from mantidprofiler_dashboard.store import RunStore

    catalog = RunStore(args.runs_dir).catalog()
    if catalog.empty:
        print(f"no runs in {args.runs_dir}")
        return
    columns = ["run_id", "label", "duration_s", "nthreads", "n_records", "fill_factor", "tags"]
    print(catalog[columns].to_string(index=False, float_format=lambda v: f"{v:.3g}"))


def _reindex(args) -> None:
    from mantidprofiler_dashboard.ingest import reindex

    rebuilt = reindex(args.runs_dir, force=args.force)
    print(f"rebuilt {len(rebuilt)} run(s)" + (": " + ", ".join(rebuilt) if rebuilt else ""))


def _serve(args) -> None:
    from mantidprofiler_dashboard.app import create_app

    create_app(args.runs_dir).run(host=args.host, port=args.port, debug=args.debug)


def main(argv=None) -> None:
    parser = argparse.ArgumentParser(prog="mantidprofiler-dashboard", description=__doc__)
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    parser.add_argument("--runs-dir", type=Path, default=DEFAULT_RUNS_DIR, help="folder of run bundles")
    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser("import", help="import raw files of one or more profiled runs")
    p.add_argument(
        "sources", nargs="+", help="timings file (algotimeregister.out) or a folder with the default file names"
    )
    p.add_argument("--cpu", type=Path, help="CPU log, if not next to the timings file as mantidprofile.txt")
    p.add_argument("--disk", type=Path, help="disk log, if not next to the timings file as mantiddisk.txt")
    p.add_argument("--label", help="name shown in the dashboard (default: the folder name)")
    p.add_argument("--script", help="script that was profiled")
    p.add_argument("--host", help="machine the run was recorded on")
    p.add_argument("--tag", action="append", default=[], help="tag for filtering (repeatable)")
    p.add_argument(
        "--disk-unit", choices=["Gbps", "GBps"], default="Gbps", help="unit of the disk log (GBps if recorded --bytes)"
    )
    p.add_argument(
        "--nthreads",
        type=int,
        help="CPUs available to the run (default: run_meta.json, else MAX_THREAD from the timings header)",
    )
    p.add_argument("--copy-raw", action="store_true", help="keep a copy of the raw files in the bundle")
    p.set_defaults(func=_import)

    p = sub.add_parser("list", help="list imported runs")
    p.set_defaults(func=_list)

    p = sub.add_parser("reindex", help="rebuild derived data (stats) after an analysis change")
    p.add_argument("--force", action="store_true", help="rebuild every run, not only outdated ones")
    p.set_defaults(func=_reindex)

    p = sub.add_parser("serve", help="start the dashboard")
    p.add_argument("--host", default="127.0.0.1")
    p.add_argument("--port", type=int, default=8050)
    p.add_argument("--debug", action="store_true")
    p.set_defaults(func=_serve)

    args = parser.parse_args(argv)
    args.func(args)


if __name__ == "__main__":
    main()
