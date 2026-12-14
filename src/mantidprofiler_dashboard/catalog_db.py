"""The benchmark database as a catalog: which batches and runs exist, and how each run went.

Reads only the view ``dashboard_runs`` of the enterprise benchmark database, as its read-only role
``dashboard_reader``. A run is keyed ``(batch_id, run_id)``, like its folder ``<batch_id>/<run_id>/``;
``script_path``, ``runner_image`` and ``repeat_id`` describe it. Optional: needs psycopg
(``pip install "mantidprofiler-dashboard[db]"``). Without a database the dashboard works on files only.

Settings come from environment variables:

    DASHBOARD_DB_NAME       the database; unset means "no database"
    DASHBOARD_DB_HOST       default 127.0.0.1 (``db`` inside docker compose)
    DASHBOARD_DB_PORT       default 5432
    DASHBOARD_DB_USER       default dashboard_reader
    DASHBOARD_DB_PASSWORD
"""

from __future__ import annotations

import os
from collections.abc import Mapping
from dataclasses import dataclass, field

import pandas as pd

BATCHES_SQL = """
    SELECT batch_id::text AS batch_id,
           min(created_at) AS created_at,
           count(*) AS n_runs,
           count(*) FILTER (WHERE handler_status <> 'SUCCESSFUL') AS n_failed,
           min(event) AS event,
           min(commit_sha) AS commit_sha,
           min(repository) AS repository
    FROM dashboard_runs
    GROUP BY batch_id
    ORDER BY min(created_at) DESC, batch_id
"""

# The transform's to-do list: runs whose raw profiler files the handler has collected
# (the handler's profiler_status and profiler_directory columns, enterprise migration eb719f42a503).
COLLECTED_SQL = """
    SELECT batch_id::text AS batch_id, run_id, profiler_directory
    FROM dashboard_runs
    WHERE profiler_status = 'collected' AND profiler_directory IS NOT NULL
    ORDER BY created_at, batch_id, run_id
"""

RUNS_SQL = """
    SELECT batch_id::text AS batch_id, run_id, repeat_id, script_path, runner_image,
           handler_status, fia_state, results_status, status_message,
           results->>'elapsed_seconds' AS elapsed_seconds,
           created_at, repository, commit_sha, event, workflow_run_url
    FROM dashboard_runs
    WHERE batch_id = %s
    ORDER BY run_id
"""


@dataclass(frozen=True)
class DatabaseSettings:
    dbname: str
    host: str = "127.0.0.1"
    port: int = 5432
    user: str = "dashboard_reader"
    password: str = field(default="", repr=False)  # kept out of logs and tracebacks

    @classmethod
    def from_env(cls, environ: Mapping[str, str] = os.environ) -> DatabaseSettings | None:
        """The DASHBOARD_DB_* variables, or None when DASHBOARD_DB_NAME is unset (files only)."""
        dbname = environ.get("DASHBOARD_DB_NAME")
        if not dbname:
            return None
        return cls(
            dbname=dbname,
            host=environ.get("DASHBOARD_DB_HOST", cls.host),
            port=int(environ.get("DASHBOARD_DB_PORT", cls.port)),
            user=environ.get("DASHBOARD_DB_USER", cls.user),
            password=environ.get("DASHBOARD_DB_PASSWORD", ""),
        )


class DatabaseCatalog:
    """Batches and runs from ``dashboard_runs``. Each call opens its own short connection, so a
    database that restarts or is briefly away costs one failed call, not a broken dashboard."""

    CONNECT_TIMEOUT_S = 5  # fail fast rather than hold a gunicorn thread

    def __init__(self, settings: DatabaseSettings):
        self.settings = settings

    def batches(self) -> pd.DataFrame:
        """One row per batch, newest first: created_at, n_runs, n_failed, event, commit_sha, repository."""
        return self._query(BATCHES_SQL)

    def runs(self, batch_id: str) -> pd.DataFrame:
        """One row per run of a batch, by run_id, with its description and outcome."""
        runs = self._query(RUNS_SQL, (batch_id,))
        # results is the benchmark's own JSON: a missing or non-numeric elapsed time becomes NaN
        runs["elapsed_seconds"] = pd.to_numeric(runs["elapsed_seconds"], errors="coerce")
        return runs

    def collected_runs(self) -> pd.DataFrame:
        """Runs with collected raw profiler files, oldest first: batch_id, run_id, profiler_directory."""
        return self._query(COLLECTED_SQL)

    def _query(self, sql: str, params: tuple = ()) -> pd.DataFrame:
        import psycopg  # optional dependency: only needed once a database is configured

        s = self.settings
        with psycopg.connect(
            host=s.host,
            port=s.port,
            dbname=s.dbname,
            user=s.user,
            password=s.password,
            connect_timeout=self.CONNECT_TIMEOUT_S,
        ) as connection:
            cursor = connection.execute(sql, params)
            columns = [column.name for column in cursor.description or []]
            return pd.DataFrame(cursor.fetchall(), columns=columns)
