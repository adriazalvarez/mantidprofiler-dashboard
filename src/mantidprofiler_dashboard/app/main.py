"""Dash app: the callbacks that tie the runs table, the figure tabs and the controls together.

The page structure is in ``layout.py`` and its look in ``assets/style.css``.
"""

from __future__ import annotations

import logging
import string
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
from dash import ALL, Dash, Input, Output, State, html, no_update

from mantidprofiler_dashboard.analysis.compare import (
    comparison_warnings,
    overall_change,
    peak_memory,
    ratios_to_baseline,
    script_changes,
    script_times,
    summarise_repeats,
    totals,
)
from mantidprofiler_dashboard.app.layout import COMPARE_FIGURES, build_layout, controls_for, run_details
from mantidprofiler_dashboard.catalog_db import DatabaseCatalog, DatabaseSettings
from mantidprofiler_dashboard.figures import REGISTRY
from mantidprofiler_dashboard.figures.compare import (
    change_color,
    describe,
    overall_change_figure,
    peak_memory_figure,
    repeat_health_figure,
    script_names,
    seconds_figure,
    totals_figure,
)
from mantidprofiler_dashboard.figures.registry import message_figure
from mantidprofiler_dashboard.store import NO_WINDOW, RunStore, Selection, Window, short_image

LOG = logging.getLogger(__name__)
ASSETS = Path(__file__).with_name("assets")


def catalog_rows(store: RunStore, session_id: str | None) -> list[dict]:
    """The runs table's rows for a session, with missing values as None so they can be sent to the page."""
    if session_id is None:
        return []
    catalog = store.catalog(session_id)
    return catalog.astype(object).where(catalog.notna(), None).to_dict("records")


def session_options(store: RunStore) -> list[dict]:
    """Dropdown entries, newest session first: label, number of runs (and failed ones) and date."""
    options = []
    for s in store.sessions():
        date = (s.get("created_utc") or "")[:10]
        failed = f", {s['n_failed']} failed" if s.get("n_failed") else ""
        text = f"{s['label']} · {s['n_runs']} run(s){failed}" + (f" · {date}" if date else "")
        options.append({"label": text, "value": s["session_id"]})
    return options


def run_set_rows(sessions: list[dict], catalog: pd.DataFrame) -> list[dict]:
    """The compare page's table: one row per batch and runner image, newest batch first, and a batch's
    images in the order its runs first use them. Runs without a recorded image form their own row."""
    if catalog.empty:
        return []
    names = {
        s["session_id"]: " · ".join(filter(None, (s["label"], (s.get("created_utc") or "")[:10]))) for s in sessions
    }
    newest_first = {s["session_id"]: i for i, s in enumerate(sessions)}
    created = {s["session_id"]: s.get("created_utc") for s in sessions}
    images = catalog["runner_image"].astype(object).where(catalog["runner_image"].notna(), "")
    pairs = pd.DataFrame({"session": catalog["session"], "runner_image": images}).drop_duplicates()
    pairs = pairs[pairs["session"].isin(newest_first)]
    pairs = pairs.iloc[pairs["session"].map(newest_first).argsort(kind="stable")]  # keeps the image order
    return [
        {
            "key": f"{session}|{image}",
            "session": session,
            "runner_image": image,
            "batch": names[session],
            "created_utc": created[session],
            "image": short_image(image) or "image not recorded",
        }
        for session, image in pairs.itertuples(index=False)
    ]


def compare_label(row: dict) -> str:
    """A run set's name under its column of the compare figures: the image, then the batch, a part a line."""
    return "<br>".join([f"<b>{row['image']}</b>", *row["batch"].split(" · ")])


# per kind of warning (``comparison_warnings``): its name, and its text, given the run set, the items and,
# for "machine", the baseline's CPU counts
WARNINGS = {
    "machine": (
        "DifferentCPUCounts",
        "{run_set} ran with {items}, while the baseline ran with {baseline}. Its times may not compare.",
    ),
    "failed repeats": (
        "FailedRepeats",
        "{run_set} has repeats of {items} that failed or recorded no time. Only the successful ones count.",
    ),
    "missing": (
        "MissingScripts",
        "{run_set} has no successful run of {items} that the baseline has. {they} left out of its comparison.",
    ),
    "not in baseline": (
        "ScriptsNotInBaseline",
        "{run_set} has {items} that the baseline lacks. {they} left out of its comparison.",
    ),
    "different clock": (
        "DifferentClocks",
        "{run_set} timed {items} with another clock than the baseline, as it was profiled on one side only. "
        "{they} left out of its comparison.",
    ),
}
WARNING_LIST_MAX = 5  # names listed in a warning before "and N more"


Segments = list[tuple[str, bool]]  # a sentence in pieces, each plain or bold


def _bold_list(names: list[str]) -> Segments:
    """Names separated by commas, each bold."""
    parts: Segments = []
    for i, name in enumerate(names):
        parts += [(", ", False)] if i else []
        parts.append((name, True))
    return parts


def listed_scripts(names: list[str]) -> Segments:
    """Scripts in a sentence: the name of one, else the count and up to ``WARNING_LIST_MAX`` names; names bold."""
    if len(names) == 1:
        return [(names[0], True)]
    more = f" and {len(names) - WARNING_LIST_MAX} more" if len(names) > WARNING_LIST_MAX else ""
    return [(f"{len(names)} scripts (", False), *_bold_list(names[:WARNING_LIST_MAX]), (f"{more})", False)]


def _sentence(template: str, **values: str | Segments) -> Segments:
    """``template`` with its fields filled from ``values`` (plain text, or segments), as segments; neighbours
    of the same weight joined."""
    parts: Segments = []
    for literal, field, _, _ in string.Formatter().parse(template):
        parts += [(literal, False)] if literal else []
        if field:
            value = values[field]
            parts += [(value, False)] if isinstance(value, str) else value
    joined: Segments = []
    for text, bold in parts:
        if joined and joined[-1][1] == bold:
            joined[-1] = (joined[-1][0] + text, bold)
        else:
            joined.append((text, bold))
    return joined


def warning_lines(warnings: list[dict], labels: dict[tuple[str, str], str]) -> list[tuple[str, Segments]]:
    """A name and a sentence per warning (``comparison_warnings``), the run set named by ``labels``. The run
    set, the scripts (named as in the figures' legends) and the CPU counts are bold."""
    scripts = sorted({item for w in warnings if w["kind"] != "machine" for item in w["items"]})
    names = script_names(scripts)
    lines = []
    for warning in warnings:
        name, template = WARNINGS[warning["kind"]]
        if warning["kind"] == "machine":
            items = _bold_list(warning["items"])
        else:
            items = listed_scripts([names[s] for s in warning["items"]])
        sentence = _sentence(
            template,
            run_set=[(labels[warning["run_set"]], True)],
            items=items,
            baseline=_bold_list(warning.get("baseline_items", [])),
            they="It is" if len(warning["items"]) == 1 else "They are",
        )
        lines.append((name, sentence))
    return lines


def oldest_first(rows: list[dict]) -> list[dict]:
    """Rows of the compare page's table, oldest batch first; a batch's images keep their order."""
    return sorted(rows, key=lambda row: row.get("created_utc") or "")


def selection_order(previous: list[dict], selected: list[dict]) -> list[dict]:
    """The selected rows in the order they were selected: rows still selected keep their place in
    ``previous``, and newly selected ones follow in the order of ``selected``."""
    keys = {row["key"] for row in selected}
    kept = [row for row in previous if row["key"] in keys]
    known = {row["key"] for row in kept}
    return kept + [row for row in selected if row["key"] not in known]


def baseline_options(selected: list[dict], current: str | None) -> tuple[list[dict], str | None]:
    """The baseline choices, the selected run sets in the order given, and the choice: ``current`` while
    it is still selected, else the oldest batch."""
    options = [{"label": f"{row['batch']} · {row['image']}", "value": row["key"]} for row in selected]
    keys = [option["value"] for option in options]
    oldest = next((row["key"] for row in oldest_first(selected)), None)
    return options, current if current in keys else oldest


def script_columns(selected: list[dict], baseline: str) -> list[dict]:
    """The Scripts table's columns: the script's name, then one per run set of ``selected`` (field ``c<i>``,
    the change against the baseline), named by its image, and its batch too when two share an image."""
    images = [row["image"] for row in selected]
    columns = [
        {
            "field": "name",
            "headerName": "Script",
            "pinned": "left",
            "flex": 2,
            "minWidth": 160,
            "filter": "agTextColumnFilter",
            "floatingFilter": True,
            "tooltipField": "tip",
        }
    ]
    for i, row in enumerate(selected):
        name = row["image"] if images.count(row["image"]) == 1 else f"{row['image']} · {row['batch'].split(' · ')[0]}"
        columns.append(
            {
                "field": f"c{i}",
                "headerName": name + (" (baseline)" if row["key"] == baseline else ""),
                "headerTooltip": f"{row['image']} · {row['batch']}",
                "valueFormatter": {"function": f"params.data.c{i}_text"},
                "cellStyle": {"function": f"params.data.c{i}_style"},
                "tooltipField": f"c{i}_tip",
                "flex": 1,
                "minWidth": 110,
            }
        )
    return columns


def script_rows(changes: pd.DataFrame, selected: list[dict], baseline: str) -> list[dict]:
    """The Scripts table's rows: per run set of ``selected`` (``c<i>`` as in ``script_columns``) the change
    from ``script_changes``, its text and colours, and the repeat counts as a tooltip. A run set without runs
    of the script leaves its cell empty.

    ``comparable``: the script has a change in a run set other than the baseline (with the baseline alone
    selected: a time in it). Comparable scripts come first, then the others, each by name.
    """
    run_sets = [(row["session"], row["runner_image"]) for row in selected]
    names = script_names(sorted(changes["script"].unique()))
    rows: dict[str, dict[str, Any]] = {
        script: {"script": script, "name": name, "comparable": False} for script, name in names.items()
    }
    for change in changes.itertuples(index=False):
        i = run_sets.index((change.session, change.runner_image))
        tip = f"{change.n_ok} of {change.n_runs} repeats successful"
        if selected[i]["key"] == baseline:
            value, text, style = 0.0, "baseline", {"color": "var(--text-muted)"}
        elif np.isnan(change.change):
            value, text, style = None, "not compared", {"color": "var(--text-muted)"}
            tip += "; not compared with the baseline: see the warnings"
        else:
            fill, ink = change_color(change.change)
            value, text, style = change.change, describe(change.change), {"backgroundColor": fill, "color": ink}
        rows[change.script].update({f"c{i}": value, f"c{i}_text": text, f"c{i}_style": style, f"c{i}_tip": tip})
        alone = len(selected) == 1 and change.n_ok > 0
        rows[change.script]["comparable"] |= alone or (not np.isnan(change.change) and selected[i]["key"] != baseline)
    for row in rows.values():
        row["tip"] = row["script"] if row["comparable"] else f"{row['script']}: no run set to compare with the baseline"
    return sorted(rows.values(), key=lambda row: (not row["comparable"], row["name"].lower()))


def ticked_scripts(ticked: list[dict] | dict | None) -> set[str]:
    """The scripts of the Scripts table's ``selectedRows``: the rows the table reports, or the
    ``{"ids": [...]}`` that ``show_scripts`` sets it to."""
    if isinstance(ticked, dict):
        return set(ticked.get("ids", []))
    return {row["script"] for row in ticked or []}


def chosen_scripts(ticked: list[dict] | dict | None, shown: list[dict] | None) -> set[str]:
    """The scripts the figures use: those ticked in the Scripts table that its filter shows (all ticked
    ones before the table reports what it shows)."""
    scripts = ticked_scripts(ticked)
    return scripts if shown is None else scripts & {row["script"] for row in shown}


def unticked_scripts(previous: list[str], rows: list[dict], ticked: list[dict] | dict | None) -> list[str]:
    """Scripts to keep unticked: the comparable ``rows`` not in ``ticked``, and those of ``previous`` that
    aren't comparable rows now, so a script stays unticked while its run sets are away. Rows that can't be
    compared can't be ticked, so they don't count as unticked."""
    listed = {row["script"] for row in rows if row.get("comparable", True)}
    return sorted({s for s in previous if s not in listed} | (listed - ticked_scripts(ticked)))


def catalog_problem(store: RunStore, error: Exception) -> str:
    """What to show in the page when the sessions or runs can't be read: the database being down,
    usually. The traceback goes to the server log."""
    source = "the database" if store.database is not None else f"the runs folder {store.root}"
    first_line = (str(error).strip().splitlines() or [""])[0]
    return f"Can't read {source} ({type(error).__name__}: {first_line}). Press Rescan to try again."


def _seconds(value) -> float | None:
    """A window bound from its input box: a number, or None when the box is empty."""
    return None if value is None or value == "" else float(value)


def render_figure(
    store: RunStore,
    figure_id: str,
    selected_rows: list[dict] | None,
    single_run: str | None,
    param_values: list[Any],
    param_ids: list[dict],
    window: Window = NO_WINDOW,
):
    """Build the figure for the current tab, selection, time window and controls."""
    spec = REGISTRY.get(figure_id)
    if spec is None:
        return message_figure(f"Unknown figure {figure_id!r}")
    keys = [row["key"] for row in (selected_rows or [])]
    if spec.scope == "single":
        keys = [single_run] if single_run in keys else keys[:1]
    if not keys:
        return message_figure("Select one or more runs in the table")
    # controls of a previous tab can still be on the page while the new tab's controls load
    values = {pid["name"]: value for pid, value in zip(param_ids, param_values) if pid["figure"] == spec.id}
    start, end = window
    if start is not None and end is not None and end <= start:
        return message_figure("The time window ends before it starts")
    try:
        return spec.render(Selection(store, keys, window), values)
    except Exception as error:  # noqa: BLE001 - show the problem in the page rather than a broken app
        LOG.exception("figure %s failed", spec.id)
        return message_figure(f"{spec.title} failed: {type(error).__name__}: {error}")


def create_app(runs_dir: Path | str, database: DatabaseSettings | None = None) -> Dash:
    """The dashboard over a runs folder, and the database's batches if one is given: the page from
    layout.py and the callbacks that drive it."""
    store = RunStore(runs_dir, DatabaseCatalog(database) if database else None)
    empty = f"no batches in database {database.dbname}" if database else f"no sessions in {store.root}"
    app = Dash(__name__, title="Mantid profiler dashboard", assets_folder=str(ASSETS))
    app.layout = build_layout(with_database=database is not None)

    @app.callback(Output("runs-page", "hidden"), Output("compare-page", "hidden"), Input("page-tabs", "value"))
    def show_page(page):
        return page != "runs", page != "compare"

    @app.callback(
        Output("run-sets-grid", "rowData"),
        Output("compare-problem", "children"),
        Input("page-tabs", "value"),
    )
    def show_run_sets(page):
        # read the batches each time the compare page is opened, so new ones appear
        if page != "compare":
            return no_update, no_update
        try:
            return run_set_rows(store.sessions(), store.catalog()), ""
        except Exception as error:  # noqa: BLE001 - say so in the page rather than leave it empty
            LOG.exception("listing the batches to compare failed")
            return [], catalog_problem(store, error)

    @app.callback(Output("run-set-count", "children"), Input("run-sets-grid", "selectedRows"))
    def count_run_sets(selected):
        return f"{len(selected or [])} selected"

    @app.callback(
        Output("run-set-order", "data"),
        Input("run-sets-grid", "selectedRows"),
        State("run-set-order", "data"),
    )
    def order_run_sets(selected, previous):
        return selection_order(previous or [], selected or [])

    @app.callback(
        Output("compare-baseline", "options"),
        Output("compare-baseline", "value"),
        Input("run-set-order", "data"),
        State("compare-baseline", "value"),
    )
    def choose_baseline(selected, current):
        return baseline_options(selected or [], current)

    @app.callback(
        Output("compare-figure", "figure"),
        Input("run-set-order", "data"),
        Input("compare-baseline", "value"),
        Input("average-repeats", "value"),
        Input("compare-tabs", "value"),
        Input("compare-scripts-grid", "selectedRows"),
        Input("compare-scripts-grid", "virtualRowData"),
    )
    def show_comparison(selected, baseline, average, tab, ticked, shown):
        rows = selected or []
        keys = [row["key"] for row in rows]
        if baseline not in keys:  # nothing selected, or the baseline is about to change
            return message_figure("Select batches to compare")
        scripts = chosen_scripts(ticked, shown)
        if not scripts:
            return message_figure("Tick scripts in the Scripts table")
        run_sets = [(row["session"], row["runner_image"]) for row in rows]
        base = run_sets[keys.index(baseline)]
        labels = [compare_label(row) for row in rows]
        position = keys.index(baseline)
        catalog = store.catalog()
        catalog = catalog[catalog["script"].isin(scripts)]
        if tab == "seconds":
            times = ratios_to_baseline(script_times(catalog, average=True), base)
            return seconds_figure(times, run_sets, labels, position)
        if tab == "totals":
            return totals_figure(totals(catalog, run_sets, base), labels, position)
        if tab == "memory":
            return peak_memory_figure(peak_memory(catalog, base), run_sets, labels, position)
        if tab == "health":
            return repeat_health_figure(summarise_repeats(catalog), run_sets, labels, position)
        ratios = ratios_to_baseline(script_times(catalog, average=bool(average)), base)
        return overall_change_figure(ratios, overall_change(ratios, run_sets), labels, position)

    @app.callback(
        Output("compare-warnings", "children"),
        Output("compare-warnings-title", "children"),
        Output("compare-warnings-box", "hidden"),
        Input("run-set-order", "data"),
        Input("compare-baseline", "value"),
        Input("compare-scripts-grid", "selectedRows"),
        Input("compare-scripts-grid", "virtualRowData"),
    )
    def warn_comparison(selected, baseline, ticked, shown):
        rows = selected or []
        keys = [row["key"] for row in rows]
        scripts = chosen_scripts(ticked, shown)
        if baseline not in keys or not scripts:
            return [], "Warnings", True
        run_sets = [(row["session"], row["runner_image"]) for row in rows]
        catalog = store.catalog()
        catalog = catalog[catalog["script"].isin(scripts)]
        warnings = comparison_warnings(catalog, run_sets, run_sets[keys.index(baseline)])
        labels = {pair: f"{row['image']} · {row['batch']}" for pair, row in zip(run_sets, rows)}
        lines = warning_lines(warnings, labels)
        items = [
            html.Li([html.Code(name, className="warning-name"), ": ", *[html.B(s) if b else s for s, b in sentence]])
            for name, sentence in lines
        ]
        return items, f"Warnings ({len(lines)})", not lines

    @app.callback(
        Output("compare-scripts-grid", "columnDefs"),
        Output("compare-scripts-grid", "rowData"),
        Output("compare-scripts-grid", "selectedRows"),
        Input("run-set-order", "data"),
        Input("compare-baseline", "value"),
        State("compare-scripts-off", "data"),
    )
    def show_scripts(selected, baseline, unticked):
        rows = selected or []
        keys = [row["key"] for row in rows]
        if baseline not in keys:
            return [], [], []
        run_sets = [(row["session"], row["runner_image"]) for row in rows]
        changes = script_changes(store.catalog(), run_sets, run_sets[keys.index(baseline)])
        table = script_rows(changes, rows, baseline)
        ticked = {
            "ids": [row["script"] for row in table if row["comparable"] and row["script"] not in (unticked or [])]
        }
        return script_columns(rows, baseline), table, ticked

    @app.callback(
        Output("compare-scripts-off", "data"),
        Input("compare-scripts-grid", "selectedRows"),
        State("compare-scripts-grid", "rowData"),
        State("compare-scripts-off", "data"),
    )
    def remember_unticked(ticked, rows, previous):
        if not rows:  # the table is empty: keep what was unticked for when it fills again
            return no_update
        return unticked_scripts(previous or [], rows, ticked)

    @app.callback(
        Output("compare-script-count", "children"),
        Input("compare-scripts-grid", "selectedRows"),
        Input("compare-scripts-grid", "virtualRowData"),
        State("compare-scripts-grid", "rowData"),
    )
    def count_scripts(ticked, shown, rows):
        comparable = sum(row["comparable"] for row in rows or [])
        others = len(rows or []) - comparable
        return f"{len(chosen_scripts(ticked, shown))} of {comparable} compared" + (
            f", {others} can't be" if others else ""
        )

    @app.callback(Output("compare-description", "children"), Input("compare-tabs", "value"))
    def describe_comparison(tab):
        return COMPARE_FIGURES[tab][1]

    @app.callback(
        Output("session", "options"),
        Output("session", "value"),
        Output("session-problem", "children"),
        Input("rescan", "n_clicks"),
        State("session", "value"),
    )
    def session_choices(_n_clicks, current):
        # on page load and on rescan: keep the chosen session if it still exists, else the newest
        try:
            options = session_options(store)
        except Exception as error:  # noqa: BLE001 - say so in the page rather than leave it empty
            LOG.exception("listing sessions failed")
            return [], None, catalog_problem(store, error)
        values = [o["value"] for o in options]
        return options, (current if current in values else (values[0] if values else None)), ""

    @app.callback(
        Output("runs-grid", "rowData"),
        Output("run-count", "children"),
        Input("session", "value"),
        Input("rescan", "n_clicks"),
    )
    def show_session(session_id, _n_clicks):
        # also on rescan: the session may be unchanged, which alone would not run this again
        try:
            rows = catalog_rows(store, session_id)
        except Exception as error:  # noqa: BLE001 - say so in the page rather than leave it empty
            LOG.exception("listing the runs of %s failed", session_id)
            return [], html.Span(catalog_problem(store, error), className="catalog-problem")
        return rows, f"{len(rows)} run(s)" if session_id else empty

    @app.callback(Output("run-details", "children"), Input("runs-grid", "cellClicked"), Input("runs-grid", "rowData"))
    def show_run_details(clicked, rows):
        # also runs on rescan, so the panel follows a re-imported run or empties if it is gone
        key = (clicked or {}).get("rowId")
        return run_details(next((row for row in rows or [] if row["key"] == key), None))

    @app.callback(
        Output("controls", "children"),
        Output("figure-description", "children"),
        Output("single-run-box", "hidden"),
        Input("figure-tabs", "value"),
    )
    def show_controls(figure_id):
        spec = REGISTRY[figure_id]
        return controls_for(spec), spec.description, spec.scope != "single"

    @app.callback(
        Output("single-run", "options"),
        Output("single-run", "value"),
        Input("runs-grid", "selectedRows"),
        State("single-run", "value"),
    )
    def single_run_choices(selected_rows, current):
        rows = selected_rows or []
        options = [{"label": row.get("label") or row["run_id"], "value": row["key"]} for row in rows]
        values = [o["value"] for o in options]
        return options, (current if current in values else (values[0] if values else None))

    @app.callback(
        Output("figure", "figure"),
        Input("figure-tabs", "value"),
        Input("runs-grid", "selectedRows"),
        Input("single-run", "value"),
        Input({"type": "param", "figure": ALL, "name": ALL}, "value"),
        Input("window-start", "value"),
        Input("window-end", "value"),
        State({"type": "param", "figure": ALL, "name": ALL}, "id"),
    )
    def update_figure(figure_id, selected_rows, single_run, param_values, window_start, window_end, param_ids):
        if figure_id is None:
            return no_update
        window = (_seconds(window_start), _seconds(window_end))
        return render_figure(store, figure_id, selected_rows, single_run, param_values, param_ids, window)

    return app
