"""Copy sessions of a runs folder into the benchmark VM's layout, as sample data for local testing.

On the VM a run's folder is named after its row in the ``benchmark_runs`` table:

    <out>/<batch_id>/session.json            batch_id: a UUID
    <out>/<batch_id>/<run_id>/meta.json ...   run_id: 1, 2, 3 ... numbered as the handler numbers them

Each session becomes one batch. The handler runs every script on every image, ``repeats`` times, and
numbers the runs script by script, then image by image, then repeat by repeat. With ``--image`` given
more than once, or ``--repeats`` above 1, each run is copied once per image and repeat in that order:
the copies are identical, so this only tests grouping, not measurements. ``runner_image`` and
``repeat_id`` are written into each copy's meta.json, for a database seed to read back.

The batch UUID is derived from the session id (and the images and repeats, if not the defaults), so
running this again gives the same ids. ``session_id`` and ``run_id`` are rewritten in the JSON files;
``sample_source`` records where each copy came from. The runs folder is only read.

    pixi run python scripts/make_batch_sample.py --out ~/mantid-linux/sample_profiles \\
        20261119T144026 20261201T164419
    pixi run python scripts/make_batch_sample.py --out ~/mantid-linux/sample_profiles \\
        --image sample.local/mantid:A --image sample.local/mantid:B --repeats 3 20261201T164419

What each numbered folder holds, from inside a batch folder (the loop keeps the runs in number order):

    for f in $(ls -v */meta.json); do grep -H -E '"(label|runner_image|repeat_id)"' "$f"; done
"""

from __future__ import annotations

import argparse
import shutil
import uuid
from pathlib import Path

from mantidprofiler_dashboard.io.bundle import META_FILE, read_meta, read_session, write_meta, write_session

NAMESPACE = uuid.uuid5(uuid.NAMESPACE_URL, "mantidprofiler-dashboard/batch-sample")
DEFAULT_IMAGE = "sample.local/mantid:7.0.0"


def batch_id_for(session_id: str, images: list[str], repeats: int) -> str:
    key = session_id if (images, repeats) == ([DEFAULT_IMAGE], 1) else f"{session_id}|{','.join(images)}|{repeats}"
    return str(uuid.uuid5(NAMESPACE, key))


def copy_session(runs_dir: Path, session_id: str, out: Path, images: list[str], repeats: int) -> None:
    source = runs_dir / session_id
    batch_id = batch_id_for(session_id, images, repeats)
    batch_dir = out / batch_id
    if batch_dir.exists():
        shutil.rmtree(batch_dir)  # generated data: start again rather than mix old and new copies
    batch_dir.mkdir(parents=True)

    session = read_session(source)
    session.update(session_id=batch_id, sample_source=session_id)
    if (images, repeats) != ([DEFAULT_IMAGE], 1):
        session["label"] = f"{session.get('label', session_id)} ({len(images)} images × {repeats} repeats, copies)"
    write_session(batch_dir, session)

    runs = sorted((p.parent for p in source.glob(f"*/{META_FILE}")), key=lambda d: read_meta(d)["start_epoch"])
    print(f"{session_id} -> {batch_id}")
    run_id = 0
    for run_dir in runs:  # the handler's order (job_scheduler.enqueue): script, then image, then repeat
        for image in images:
            for repeat_id in range(1, repeats + 1):
                run_id += 1  # the handler numbers runs from 1
                target = batch_dir / str(run_id)
                shutil.copytree(run_dir, target, ignore=shutil.ignore_patterns(META_FILE))
                meta = read_meta(run_dir)
                meta.update(
                    run_id=str(run_id),
                    runner_image=image,
                    repeat_id=repeat_id,
                    sample_source=f"{session_id}/{run_dir.name}",
                )
                write_meta(target, meta)  # last, as in ingest: a folder only counts as a run once meta.json exists
                print(f"  {run_id}: {run_dir.name}  {image}  repeat {repeat_id}")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("sessions", nargs="+", help="session ids to copy")
    parser.add_argument("--runs-dir", type=Path, default=Path("runs"), help="folder of sessions to read")
    parser.add_argument("--out", type=Path, required=True, help="folder to write the batches to")
    parser.add_argument(
        "--image", action="append", dest="images", help=f"runner image to record (repeatable; default {DEFAULT_IMAGE})"
    )
    parser.add_argument("--repeats", type=int, default=1, help="copies of each run per image (default 1)")
    args = parser.parse_args()
    images = args.images or [DEFAULT_IMAGE]
    if args.repeats < 1 or len(set(images)) != len(images):
        parser.error("repeats must be at least 1 and images distinct")
    for session_id in args.sessions:
        copy_session(args.runs_dir, session_id, args.out.expanduser(), images, args.repeats)


if __name__ == "__main__":
    main()
