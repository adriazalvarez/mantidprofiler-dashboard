"""Entry point for a production WSGI server, such as gunicorn.

    DASHBOARD_RUNS_DIR=/data/runs gunicorn mantidprofiler_dashboard.wsgi:server

A WSGI server imports this module and calls ``server``; it passes no command-line arguments, so the
runs folder comes from the DASHBOARD_RUNS_DIR environment variable (default: ``runs``, relative to
the working directory, as for ``mantidprofiler-dashboard serve``). With DASHBOARD_DB_NAME set, the
benchmark database lists the batches and runs (see ``catalog_db`` for the DASHBOARD_DB_* variables).
"""

import os

from mantidprofiler_dashboard.app import create_app
from mantidprofiler_dashboard.catalog_db import DatabaseSettings

app = create_app(os.environ.get("DASHBOARD_RUNS_DIR", "runs"), DatabaseSettings.from_env())
server = app.server  # the Flask app inside Dash: the WSGI callable
