"""Page structure. Elements get class names only; how they look is in ``assets/style.css``.

The layout is generated from the figure registry, so this module does not change when figures are
added.
"""

from __future__ import annotations

import dash_ag_grid as dag
from dash import dcc, html

from mantidprofiler_dashboard.figures import REGISTRY
from mantidprofiler_dashboard.figures.registry import FigureSpec, Param, message_figure


def _fmt(spec: str) -> dict:
    return {"function": f"params.value == null ? '' : d3.format('{spec}')(params.value)"}


# Default column order; columns can still be dragged around in the table.
COLUMN_DEFS: list[dict] = [
    {"field": "label", "headerName": "Run", "pinned": "left", "minWidth": 200},
    {"field": "run_id", "headerName": "Run id", "minWidth": 220},
    {"field": "script", "minWidth": 200},
    {"field": "start_utc", "headerName": "Start (UTC)", "minWidth": 180},
    {
        "field": "duration_s",
        "headerName": "Duration (s)",
        "valueFormatter": _fmt(".1f"),
        "filter": "agNumberColumnFilter",
    },
    {"field": "nthreads", "headerName": "CPUs available", "filter": "agNumberColumnFilter"},
    {"field": "n_algorithms", "headerName": "Algorithms", "filter": "agNumberColumnFilter"},
    {"field": "n_records", "headerName": "Records", "filter": "agNumberColumnFilter"},
    {
        "field": "fill_factor",
        "headerName": "Fill factor",
        "valueFormatter": _fmt(".1%"),
        "filter": "agNumberColumnFilter",
    },
    {"field": "mantid_version", "headerName": "Mantid"},
    {"field": "host"},
    {"field": "tags"},
    {"field": "warnings", "tooltipField": "warnings"},
]

# With a database, after the Run column: what each run was and how it ended. Filter the Group column
# and use the select-all box to select every repeat of a script on one image.
DATABASE_COLUMN_DEFS: list[dict] = [
    {"field": "group", "headerName": "Group", "minWidth": 200},
    {"field": "image", "headerName": "Image", "tooltipField": "runner_image"},
    {"field": "repeat_id", "headerName": "Repeat", "filter": "agNumberColumnFilter", "maxWidth": 110},
    {
        "field": "handler_status",
        "headerName": "Status",
        "cellClassRules": {"status-failed": "params.value != null && params.value !== 'SUCCESSFUL'"},
    },
    {
        "field": "elapsed_seconds",
        "headerName": "Elapsed (s)",
        "headerTooltip": "The benchmark's own elapsed time, from its results",
        "valueFormatter": _fmt(".1f"),
        "filter": "agNumberColumnFilter",
    },
    {"field": "status_message", "headerName": "Message", "tooltipField": "status_message", "minWidth": 200},
]


def column_defs(with_database: bool) -> list[dict]:
    """The run table's columns: the database's right after the Run column, if there is a database."""
    return COLUMN_DEFS[:1] + (DATABASE_COLUMN_DEFS if with_database else []) + COLUMN_DEFS[1:]


# ---------------------------------------------------------------- building blocks


def panel(title: str, *children, actions: list | None = None, class_name: str = "") -> html.Section:
    """A card with a header row (title on the left, ``actions`` on the right) and a body."""
    header = html.Div(
        [html.H2(title, className="panel-title"), html.Div(actions or [], className="panel-actions")],
        className="panel-header",
    )
    return html.Section([header, html.Div(list(children), className="panel-body")], className=f"panel {class_name}")


def field(label: str, control, **kwargs) -> html.Label:
    """A control with its label in front."""
    return html.Label([html.Span(label, className="field-label"), control], className="field", **kwargs)


def toolbar(*children, **kwargs) -> html.Div:
    """A row of controls that wraps when it runs out of space."""
    return html.Div(list(children), className="toolbar", **kwargs)


# ---------------------------------------------------------------- figure controls


def control_for(spec: FigureSpec, param: Param):
    """The UI control of one figure parameter."""
    control_id = {"type": "param", "figure": spec.id, "name": param.name}
    if param.kind == "bool":
        return dcc.Checklist(
            id=control_id,
            options=[{"label": param.label, "value": "on"}],
            value=["on"] if param.default else [],
            inline=True,
            className="field field-check",
        )
    if param.kind == "choice":
        control = dcc.Dropdown(
            id=control_id,
            options=[{"label": label, "value": value} for label, value in param.choices],
            value=param.default,
            clearable=False,
            className="control-select",
        )
    else:
        control = dcc.Input(
            id=control_id,
            type="number",
            value=param.default,
            min=param.minimum,
            max=param.maximum,
            step=param.step if param.step is not None else ("any" if param.kind == "float" else 1),
            debounce=True,
            className="control-number",
        )
    return field(param.label, control)


def controls_for(spec: FigureSpec) -> list:
    return [control_for(spec, p) for p in spec.params]


# ---------------------------------------------------------------- page


def runs_panel(with_database: bool = False) -> html.Section:
    grid = dag.AgGrid(
        id="runs-grid",
        className="runs-grid",
        columnDefs=column_defs(with_database),
        rowData=[],
        getRowId="params.data.key",  # <session>/<run_id>
        defaultColDef={"sortable": True, "resizable": True, "filter": True, "floatingFilter": True},
        dashGridOptions={
            # click selects a row, ctrl-click adds or removes one, shift-click selects a range;
            # dragging across rows selects them too (assets/drag_select.js)
            "rowSelection": {
                "mode": "multiRow",
                "checkboxes": False,
                "headerCheckbox": True,
                "selectAll": "filtered",  # the header box selects the rows the filters show, not every row
                "enableClickSelection": True,
                # a run the database lists but that left no profile has nothing to plot
                "isRowSelectable": {"function": "params.data.has_profile !== false"},
            },
            "rowClassRules": {"run-no-profile": "params.data.has_profile === false"},
            # the column that holds the select-all checkbox: narrow, and first
            "selectionColumnDef": {"pinned": "left", "width": 44, "minWidth": 44, "maxWidth": 44, "resizable": False},
            "tooltipShowDelay": 300,
        },
        style={"height": "100%"},  # the grid fills its panel; the panel's size is set in the stylesheet
    )
    # one session at a time; the newest is chosen when the page opens (main.py)
    session = field(
        "Session",
        dcc.Dropdown(id="session", clearable=False, searchable=True, className="control-select session-select"),
    )
    return panel(
        "Runs",
        html.Div([session, html.P(id="session-problem", className="catalog-problem")], className="session-bar"),
        html.Div(grid, className="runs-grid-box"),
        actions=[
            html.Span(id="run-count", className="muted"),
            html.Button("Rescan", id="rescan", n_clicks=0, title="Read the sessions and runs again"),
        ],
        class_name="runs-panel",
    )


WIDE_FACTS = ("Script", "Start (UTC)", "Image", "Message")  # long values: a whole row of the panel


def _number(value, spec: str, unit: str = "") -> str:
    return "–" if value is None else f"{value:{spec}}{unit}"


def _start(value: str | None) -> str:
    # 2026-11-19T14:40:32+00:00 -> 2026-11-19 14:40:32
    return "–" if not value else value.replace("T", " ").split("+")[0]


def run_details(row: dict | None) -> list:
    """Children of the run details panel: what the table knows about one run."""
    if row is None:
        return [html.P("Click a run in the table to see its details here.", className="muted run-details-empty")]
    tags = [t for t in (row.get("tags") or "").split(", ") if t]
    warnings = [w for w in (row.get("warnings") or "").split(" | ") if w]
    logs = [name for name, present in (("CPU", row.get("has_cpu")), ("disk", row.get("has_disk"))) if present]
    has_profile = row.get("has_profile") is not False
    # from the database, when there is one
    benchmark = [
        ("Status", row.get("handler_status") or "–"),
        ("Image", row.get("runner_image") or "–"),
        ("Repeat", _number(row.get("repeat_id"), ".0f")),
        ("Elapsed", _number(row.get("elapsed_seconds"), ".1f", " s")),
        ("Message", row.get("status_message") or "–"),
    ]
    profile = [
        ("Script", row.get("script") or "–"),
        ("Start (UTC)", _start(row.get("start_utc"))),
        ("Duration", _number(row.get("duration_s"), ".1f", " s")),
        ("CPUs available", _number(row.get("nthreads"), ".0f")),
        ("Algorithms", _number(row.get("n_algorithms"), ".0f")),
        ("Records", _number(row.get("n_records"), ".0f")),
        ("Fill factor", _number(row.get("fill_factor"), ".1%")),
        ("Mantid", row.get("mantid_version") or "–"),
        ("Host", row.get("host") or "–"),
        ("Logs", " and ".join(logs) or "none"),
    ]
    facts = (benchmark if row.get("handler_status") else []) + (profile if has_profile else [])
    header = html.Div(
        [
            html.H2(row.get("label") or row["run_id"], className="panel-title"),
            html.Code(row["key"], className="run-id"),
            *[html.Span(tag, className="chip") for tag in tags],
        ],
        className="run-details-header",
    )
    body = html.Dl(
        [
            # the script name and start time are long, so they get two columns; the tooltip shows a
            # value whole if it still does not fit
            html.Div(
                [html.Dt(name), html.Dd(value, title=value)],
                className="fact fact--wide" if name in WIDE_FACTS else "fact",
            )
            for name, value in facts
        ],
        className="facts",
    )
    children = [header, body]
    if not has_profile:
        children.append(html.P("This run left no profile, so there is nothing to plot.", className="muted"))
    if warnings:
        children.append(html.Ul([html.Li(w) for w in warnings], className="run-warnings"))
    return children


def details_panel() -> html.Section:
    return html.Section(run_details(None), id="run-details", className="panel run-details")


def figure_panel() -> html.Section:
    specs = list(REGISTRY.values())
    tabs = dcc.Tabs(
        id="figure-tabs",
        value=specs[0].id,
        className="figure-tabs",
        children=[
            dcc.Tab(label=s.title, value=s.id, className="figure-tab", selected_className="figure-tab--selected")
            for s in specs
        ],
    )
    single_run = field(
        "Run", dcc.Dropdown(id="single-run", clearable=False, className="control-select control-select--wide")
    )
    # shared by every tab, so it stays set when the tab changes; empty = no limit
    window = field(
        "Time window (s)",
        html.Div(
            [
                dcc.Input(
                    id="window-start",
                    type="number",
                    min=0,
                    step="any",
                    debounce=True,
                    placeholder="from",
                    className="control-number",
                ),
                html.Span("–", className="muted"),
                dcc.Input(
                    id="window-end",
                    type="number",
                    min=0,
                    step="any",
                    debounce=True,
                    placeholder="to",
                    className="control-number",
                ),
            ],
            className="window-inputs",
        ),
        title="Only what happens between these times, in seconds from each run's start, counts in the figures. "
        "Calls crossing a boundary are cut to the window.",
    )
    return html.Section(
        [
            tabs,
            html.P(id="figure-description", className="figure-description"),
            toolbar(window, html.Div(single_run, id="single-run-box", hidden=True)),
            html.Div(id="controls", className="toolbar"),
            dcc.Loading(
                dcc.Graph(id="figure", className="figure", config={"scrollZoom": True, "displaylogo": False}),
                type="dot",
                color="var(--accent)",
            ),
        ],
        className="panel figure-panel",
    )


PAGES = {"runs": "Runs", "compare": "Compare batches"}


def page_tabs() -> dcc.Tabs:
    """Switches pages. Both stay in the layout; the inactive one is hidden, so each keeps its state."""
    return dcc.Tabs(
        id="page-tabs",
        value="runs",
        className="page-tabs",
        children=[
            dcc.Tab(label=label, value=page, className="page-tab", selected_className="page-tab--selected")
            for page, label in PAGES.items()
        ],
    )


def run_sets_panel() -> html.Section:
    """One row per batch and runner image."""
    grid = dag.AgGrid(
        id="run-sets-grid",
        className="runs-grid",
        columnDefs=[
            {"field": "batch", "headerName": "Batch", "flex": 2, "minWidth": 200},
            {"field": "image", "headerName": "Image", "flex": 1, "minWidth": 140},
        ],
        rowData=[],
        getRowId="params.data.key",  # <batch>|<runner image>
        defaultColDef={"sortable": True, "resizable": True, "filter": True, "floatingFilter": True},
        dashGridOptions={
            # same selection as the runs table; the header box selects filtered rows only
            "rowSelection": {
                "mode": "multiRow",
                "checkboxes": False,
                "headerCheckbox": True,
                "selectAll": "filtered",
                "enableClickSelection": True,
            },
            "selectionColumnDef": {"pinned": "left", "width": 44, "minWidth": 44, "maxWidth": 44, "resizable": False},
        },
        style={"height": "100%"},
    )
    return panel(
        "Batches",
        html.P(id="compare-problem", className="catalog-problem"),
        html.Div(grid, className="runs-grid-box"),
        actions=[html.Span(id="run-set-count", className="muted")],
        class_name="runs-panel",
    )


def scripts_panel() -> html.Section:
    """One row per script of the selected run sets; the columns, one per run set, come with the rows."""
    grid = dag.AgGrid(
        id="compare-scripts-grid",
        className="runs-grid",
        columnDefs=[],
        rowData=[],
        getRowId="params.data.script",
        # run set names wrap: the column is narrow
        defaultColDef={"sortable": True, "resizable": True, "wrapHeaderText": True, "autoHeaderHeight": True},
        dashGridOptions={
            # rows are selected by click, ctrl-click and drag (drag_select.js); the header box selects the rows
            # the filter shows. The figures use the selected rows the filter shows.
            "rowSelection": {
                "mode": "multiRow",
                "checkboxes": False,
                "headerCheckbox": True,
                "selectAll": "filtered",
                "enableClickSelection": True,
                # a script no run set compares with the baseline has nothing to plot
                "isRowSelectable": {"function": "params.data.comparable"},
            },
            "rowClassRules": {"script-not-comparable": "!params.data.comparable"},
            "selectionColumnDef": {"pinned": "left", "width": 44, "minWidth": 44, "maxWidth": 44, "resizable": False},
            "tooltipShowDelay": 300,
        },
        style={"height": "100%"},
    )
    return panel(
        "Scripts",
        html.Div(grid, className="runs-grid-box"),
        actions=[html.Span(id="compare-script-count", className="muted")],
        class_name="runs-panel",
    )


# tab id: (title, description)
COMPARE_FIGURES = {
    "overall": (
        "Overall change",
        "Time saved against the baseline: each script (top), and the geometric mean over the scripts each run "
        "set shares with the baseline (bottom). Faster is up.",
    ),
    "seconds": (
        "Time in seconds",
        "The time of each script in each run set, stacked: the height is the total. Only the scripts each "
        "run set shares with the baseline; each script counts by the mean of its repeats.",
    ),
    "totals": (
        "CPU work and total time",
        "Summed time and CPU work of the scripts each run set shares with the baseline, against the baseline's "
        "sums; more is up, and long scripts weigh more. Each script counts by the mean of its repeats.",
    ),
    "memory": (
        "Peak memory",
        "The largest resident memory each script reached: the mean of its repeats, with a bar from the "
        "smallest to the largest. More is up; the hover gives the change against the baseline. Profiled runs only.",
    ),
    "health": (
        "Repeat health",
        "The spread of each script's repeats, (max - min) / mean. Above 10% the repeats disagree: the runner "
        "may have had a problem. A cross: some repeats failed.",
    ),
}


def compare_figure_panel() -> html.Section:
    """Figures of the selected run sets against the baseline one."""
    tabs = dcc.Tabs(
        id="compare-tabs",
        value=next(iter(COMPARE_FIGURES)),
        className="figure-tabs",
        children=[
            dcc.Tab(label=title, value=name, className="figure-tab", selected_className="figure-tab--selected")
            for name, (title, _) in COMPARE_FIGURES.items()
        ],
    )
    baseline = field(
        "Baseline",
        dcc.Dropdown(
            id="compare-baseline",
            clearable=False,
            placeholder="select batches in the table",
            className="control-select control-select--wide",
        ),
    )
    average = dcc.Checklist(
        id="average-repeats",
        options=[
            {
                "label": html.Span(
                    "Average repeats",
                    title="Ticked: each script's repeats in a batch count as their mean. "
                    "Unticked: each repeat counts on its own.",
                ),
                "value": "on",
            }
        ],
        value=["on"],
        inline=True,
        className="field field-check",
    )
    return html.Section(
        [
            tabs,
            html.P(id="compare-description", className="figure-description"),
            toolbar(baseline, average),
            dcc.Loading(
                dcc.Graph(
                    id="compare-figure",
                    className="figure",
                    figure=message_figure("Select batches to compare"),
                    config={"displaylogo": False},
                ),
                type="dot",
                color="var(--accent)",
            ),
            html.Div(
                [html.H3("Warnings", id="compare-warnings-title"), html.Ul(id="compare-warnings")],
                id="compare-warnings-box",
                className="compare-warnings",
                hidden=True,
            ),
        ],
        className="panel figure-panel",
    )


def compare_page() -> html.Div:
    return html.Div(
        [
            html.Aside([run_sets_panel(), scripts_panel()], className="side-column"),
            html.Main(compare_figure_panel(), className="main-column"),
            dcc.Store(id="run-set-order", data=[]),  # the selected rows, in the order they were selected
            dcc.Store(id="compare-scripts-off", data=[]),  # scripts unticked in the Scripts table
        ],
        id="compare-page",
        className="workspace",
        hidden=True,
    )


def build_layout(with_database: bool = False) -> html.Div:
    return html.Div(
        [
            html.Header(
                [html.H1("Mantid profiler dashboard", className="app-title"), page_tabs()],
                className="app-header",
            ),
            html.Div(
                [
                    # details of the clicked run sit above the table it was clicked in, so the
                    # figure starts at the top of the page
                    html.Aside([details_panel(), runs_panel(with_database)], className="side-column"),
                    html.Main(figure_panel(), className="main-column"),
                ],
                id="runs-page",
                className="workspace",
            ),
            compare_page(),
        ],
        className="app",
    )
