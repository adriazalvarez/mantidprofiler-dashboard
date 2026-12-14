"""The two halves of the package stay apart, so either could move to its own repo or image.

- The serving side (the web app, figures, store, database catalog, wsgi) never loads the raw-file
  parsers or the importer: the dashboard container only reads bundles.
- The data side (raw parsers, bundle format, analysis, importer) never loads Dash, plotly, psycopg or
  the serving modules: a transform step can run without any of them.

Each check imports one side in a fresh Python process and lists what got loaded, so imports pulled in
indirectly count too.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys

PACKAGE = "mantidprofiler_dashboard"

SERVING = [f"{PACKAGE}.app", f"{PACKAGE}.figures", f"{PACKAGE}.store", f"{PACKAGE}.catalog_db", f"{PACKAGE}.wsgi"]
DATA = [f"{PACKAGE}.io.raw", f"{PACKAGE}.io.bundle", f"{PACKAGE}.analysis.stats", f"{PACKAGE}.analysis.tree",
        f"{PACKAGE}.ingest", f"{PACKAGE}.transform"]  # fmt: skip

DATA_ONLY = [f"{PACKAGE}.io.raw", f"{PACKAGE}.ingest", f"{PACKAGE}.analysis.tree", f"{PACKAGE}.transform"]
SERVING_ONLY = [*SERVING, "dash", "plotly", "dash_ag_grid", "psycopg"]


def loaded_modules(modules: list[str]) -> set[str]:
    """Every module loaded by importing ``modules`` in a new process."""
    code = (
        "import importlib, json, sys\n"
        f"for name in {modules!r}:\n"
        "    importlib.import_module(name)\n"
        "print(json.dumps(sorted(sys.modules)))\n"
    )
    # wsgi builds the app when imported: files only, over a folder that doesn't need to exist
    env = {k: v for k, v in os.environ.items() if not k.startswith("DASHBOARD_")}
    env["DASHBOARD_RUNS_DIR"] = "no-such-folder"
    result = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, env=env, check=True)
    return set(json.loads(result.stdout))


def test_serving_side_never_loads_the_importer():
    loaded = loaded_modules(SERVING)
    assert loaded.isdisjoint(DATA_ONLY), sorted(loaded & set(DATA_ONLY))


def test_data_side_never_loads_the_web_app():
    loaded = loaded_modules(DATA)
    assert loaded.isdisjoint(SERVING_ONLY), sorted(loaded & set(SERVING_ONLY))
