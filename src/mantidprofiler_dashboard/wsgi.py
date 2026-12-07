"""Entry point for a production WSGI server, such as gunicorn.

    DASHBOARD_RUNS_DIR=/data/runs gunicorn mantidprofiler_dashboard.wsgi:server

A WSGI server imports this module and calls ``server``; it passes no command-line arguments, so the
runs folder comes from the DASHBOARD_RUNS_DIR environment variable (default: ``runs``, relative to
the working directory, as for ``mantidprofiler-dashboard serve``).
"""

import os

from mantidprofiler_dashboard.app import create_app

app = create_app(os.environ.get("DASHBOARD_RUNS_DIR", "runs"))
server = app.server  # the Flask app inside Dash: the WSGI callable
