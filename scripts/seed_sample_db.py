"""Fill a local benchmark database with fake ``benchmark_runs`` rows matching the sample batches.

Reads the folders made by ``make_batch_sample.py`` and writes, for each batch:

- one successful row per run folder: ``batch_id`` and ``run_id`` from the folder names, the image and
  repeat from its meta.json, and the values the enterprise handler stores for a successful FIA job;
- one extra failed row with no folder, as for a script that failed on FIA and left no profile.

Each batch's rows are deleted and written again, in one transaction, so running this twice is safe.

Connects like the enterprise repo's Alembic ``env.py``: to 127.0.0.1:5432, with the credentials in
the env file named by POSTGRES_ENV_FILE (or --env-file). **It refuses any env file whose name doesn't
end in .local**, because with an SSH tunnel open 127.0.0.1:5432 is the VM's real database.

    export POSTGRES_ENV_FILE=~/mantid-linux/enterprise/src/infrastructure/.postgres_env.local
    pixi run python scripts/seed_sample_db.py ~/mantid-linux/sample_profiles --dry-run
    pixi run python scripts/seed_sample_db.py ~/mantid-linux/sample_profiles
"""

from __future__ import annotations

import argparse
import hashlib
import os
import sys
from datetime import datetime
from pathlib import Path

from mantidprofiler_dashboard.io.bundle import META_FILE, SESSION_FILE, read_meta, read_session

DEFAULT_IMAGE = "sample.local/mantid:7.0.0"  # as in make_batch_sample.py
SCRIPT_DIR = "src/benchmarking/scripts/Sample"  # a made-up folder, so a sample row can't pass for a real one
COLUMNS = [
    "batch_id", "run_id", "repeat_id", "fia_job_id", "request_id", "script_path", "runner_image",
    "repository", "commit_sha", "event", "workflow_run_url", "handler_status", "fia_state",
    "results_status", "status_message", "stacktrace", "results", "created_at",
]  # fmt: skip
SAMPLE_TRACEBACK = 'Traceback (most recent call last):\n  File "failing_script.py", line 1\nRuntimeError: sample'


def read_env_file(path: Path) -> dict[str, str]:
    """KEY=VALUE lines, as in a compose env file; comments and blank lines skipped."""
    values = {}
    for line in path.read_text().splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            key, value = line.split("=", 1)
            values[key.strip()] = value.strip().strip("\"'")
    return values


def sample_rows(batch_dir: Path) -> list[dict]:
    """The rows for one sample batch: one per run folder, then one failed run without a folder."""
    from psycopg.types.json import Jsonb

    batch_id = batch_dir.name
    session = read_session(batch_dir)
    source = session.get("sample_source", batch_id)
    common = {
        "batch_id": batch_id,
        "request_id": f"sample.local/enterprise:{source}",
        "repository": "sample.local/enterprise",
        "commit_sha": hashlib.sha1(batch_id.encode()).hexdigest(),  # fake, but stable and the right shape
        "event": "push",
        "workflow_run_url": None,
        "fia_job_id": None,
    }
    rows = []
    run_dirs = sorted((p.parent for p in batch_dir.glob(f"*/{META_FILE}")), key=lambda d: int(d.name))
    for run_dir in run_dirs:
        meta = read_meta(run_dir)
        rows.append(
            common
            | {
                "run_id": int(run_dir.name),
                "repeat_id": int(meta.get("repeat_id", 1)),
                "script_path": f"{SCRIPT_DIR}/{meta['label']}.py",
                "runner_image": meta.get("runner_image", DEFAULT_IMAGE),
                "handler_status": "SUCCESSFUL",
                "fia_state": "SUCCESSFUL",
                "results_status": "retrieved",
                "status_message": "Benchmark completed successfully.",
                "stacktrace": None,
                "results": Jsonb({"schema_version": 1, "elapsed_seconds": meta["duration_s"]}),
                "created_at": datetime.fromisoformat(meta["start_utc"]),
            }
        )
    rows.append(
        common
        | {
            "run_id": len(rows) + 1,
            "repeat_id": 1,
            "script_path": f"{SCRIPT_DIR}/failing_script.py",
            "runner_image": rows[0]["runner_image"] if rows else DEFAULT_IMAGE,
            "handler_status": "UNSUCCESSFUL",
            "fia_state": "UNSUCCESSFUL",
            "results_status": "not_expected",
            "status_message": "Sample failure: the script raised, so no results or profile exist.",
            "stacktrace": SAMPLE_TRACEBACK,
            "results": None,
            "created_at": rows[-1]["created_at"] if rows else datetime.fromisoformat(session["created_utc"]),
        }
    )
    return rows


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("profiles", type=Path, help="the sample folder, e.g. ~/mantid-linux/sample_profiles")
    parser.add_argument("--env-file", type=Path, default=os.environ.get("POSTGRES_ENV_FILE"), help="database login")
    parser.add_argument("--dry-run", action="store_true", help="print the rows instead of writing them")
    args = parser.parse_args()

    batches = sorted(p.parent for p in args.profiles.expanduser().glob(f"*/{SESSION_FILE}"))
    if not batches:
        parser.error(f"no batches (folders with {SESSION_FILE}) in {args.profiles}")
    rows = {batch.name: sample_rows(batch) for batch in batches}

    if args.dry_run:
        for batch_id, batch_rows in rows.items():
            print(batch_id)
            for row in batch_rows:
                print(f"  {row['run_id']:>3}  {row['handler_status']:<12}  repeat {row['repeat_id']}  "
                      f"{row['runner_image']:<28}  {row['script_path']}")  # fmt: skip
        return 0

    if args.env_file is None:
        parser.error("set POSTGRES_ENV_FILE or pass --env-file")
    env_file = args.env_file.expanduser()
    if not env_file.name.endswith(".local"):
        print(f"Refusing {env_file}: only an env file ending in .local (a local database) may be seeded.",
              file=sys.stderr)  # fmt: skip
        return 1
    login = read_env_file(env_file)

    import psycopg

    insert = (
        f"INSERT INTO benchmark_runs ({', '.join(COLUMNS)}) VALUES ({', '.join(f'%({column})s' for column in COLUMNS)})"
    )
    with psycopg.connect(
        host="127.0.0.1",
        port=5432,
        user=login["POSTGRES_USER"],
        password=login["POSTGRES_PASSWORD"],
        dbname=login["POSTGRES_DB"],
    ) as connection:  # one transaction: committed at the end, rolled back on any error
        for batch_id, batch_rows in rows.items():
            deleted = connection.execute("DELETE FROM benchmark_runs WHERE batch_id = %s", (batch_id,)).rowcount
            connection.cursor().executemany(insert, batch_rows)
            print(f"{batch_id}: {len(batch_rows)} rows written ({deleted} replaced)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
