"""Copy sessions of a runs folder into the benchmark VM's layout, as sample data for local testing.

On the VM a run's folder is named after its row in the ``benchmark_runs`` table:

    <out>/<batch_id>/session.json            batch_id: a UUID
    <out>/<batch_id>/<run_id>/meta.json ...   run_id: 1, 2, 3 ... in start order, as the handler numbers them

Each session becomes one batch. Its UUID is derived from the session id, so running this again
gives the same ids (a database seed can rely on them). ``session_id`` and ``run_id`` are rewritten
in the JSON files; ``sample_source`` records where each copy came from. The runs folder is only read.

    pixi run python scripts/make_batch_sample.py --out ~/mantid-linux/sample_profiles \\
        20261119T144026 20261201T164419
"""

from __future__ import annotations

import argparse
import shutil
import uuid
from pathlib import Path

from mantidprofiler_dashboard.io.bundle import META_FILE, read_meta, read_session, write_meta, write_session

NAMESPACE = uuid.uuid5(uuid.NAMESPACE_URL, "mantidprofiler-dashboard/batch-sample")


def batch_id_for(session_id: str) -> str:
    return str(uuid.uuid5(NAMESPACE, session_id))


def copy_session(runs_dir: Path, session_id: str, out: Path) -> None:
    source = runs_dir / session_id
    batch_id = batch_id_for(session_id)
    batch_dir = out / batch_id
    if batch_dir.exists():
        shutil.rmtree(batch_dir)  # generated data: start again rather than mix old and new copies
    batch_dir.mkdir(parents=True)

    session = read_session(source)
    session.update(session_id=batch_id, sample_source=session_id)
    write_session(batch_dir, session)

    runs = sorted((p.parent for p in source.glob(f"*/{META_FILE}")), key=lambda d: read_meta(d)["start_epoch"])
    print(f"{session_id} -> {batch_id}")
    for run_id, run_dir in enumerate(runs, start=1):  # the handler numbers runs from 1 (job_scheduler.enqueue)
        target = batch_dir / str(run_id)
        shutil.copytree(run_dir, target, ignore=shutil.ignore_patterns(META_FILE))
        meta = read_meta(run_dir)
        meta.update(run_id=str(run_id), sample_source=f"{session_id}/{run_dir.name}")
        write_meta(target, meta)  # last, as in ingest: a folder only counts as a run once meta.json exists
        print(f"  {run_id}: {run_dir.name}")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("sessions", nargs="+", help="session ids to copy")
    parser.add_argument("--runs-dir", type=Path, default=Path("runs"), help="folder of sessions to read")
    parser.add_argument("--out", type=Path, required=True, help="folder to write the batches to")
    args = parser.parse_args()
    for session_id in args.sessions:
        copy_session(args.runs_dir, session_id, args.out.expanduser())


if __name__ == "__main__":
    main()
