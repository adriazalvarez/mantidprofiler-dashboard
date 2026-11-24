"""Dash app. Layout and controls are generated from the figure registry, so this module does not
change when figures are added."""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Any

import dash_ag_grid as dag
from dash import ALL, Dash, Input, Output, State, dcc, html, no_update

from mantidprofiler_dashboard.figures import REGISTRY
from mantidprofiler_dashboard.figures.registry import FigureSpec, Param, message_figure
from mantidprofiler_dashboard.store import RunStore, Selection

LOG = logging.getLogger(__name__)


def _fmt(spec: str) -> dict:
    return {"function": f"params.value == null ? '' : d3.format('{spec}')(params.value)"}


COLUMN_DEFS = [
    {"field": "label", "headerName": "Run", "pinned": "left", "minWidth": 200},
    {"field": "script"},
    {"field": "tags"},
    {"field": "start_utc", "headerName": "Start (UTC)", "minWidth": 180},
    {
        "field": "duration_s",
        "headerName": "Duration (s)",
        "valueFormatter": _fmt(".1f"),
        "filter": "agNumberColumnFilter",
    },
    {"field": "nthreads", "headerName": "Threads", "filter": "agNumberColumnFilter"},
    {
        "field": "fill_factor",
        "headerName": "Fill factor",
        "valueFormatter": _fmt(".1%"),
        "filter": "agNumberColumnFilter",
    },
    {"field": "n_records", "headerName": "Records", "filter": "agNumberColumnFilter"},
    {"field": "n_algorithms", "headerName": "Algorithms", "filter": "agNumberColumnFilter"},
    {"field": "host"},
    {"field": "mantid_version", "headerName": "Mantid"},
    {"field": "warnings", "tooltipField": "warnings"},
    {"field": "run_id", "headerName": "Run id"},
]


def catalog_rows(store: RunStore) -> list[dict]:
    catalog = store.catalog()
    return catalog.astype(object).where(catalog.notna(), None).to_dict("records")


def control_for(spec: FigureSpec, param: Param):
    """The UI control of one figure parameter."""
    control_id = {"type": "param", "figure": spec.id, "name": param.name}
    if param.kind == "bool":
        return dcc.Checklist(
            id=control_id,
            options=[{"label": " " + param.label, "value": "on"}],
            value=["on"] if param.default else [],
            inline=True,
        )
    if param.kind == "choice":
        control = dcc.Dropdown(
            id=control_id,
            options=[{"label": label, "value": value} for label, value in param.choices],
            value=param.default,
            clearable=False,
            style={"minWidth": "220px"},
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
            style={"width": "90px"},
        )
    return html.Label([param.label + " ", control], style={"display": "flex", "gap": "6px", "alignItems": "center"})


def controls_for(spec: FigureSpec) -> list:
    return [html.Div(control_for(spec, p)) for p in spec.params]


def build_layout() -> html.Div:
    specs = list(REGISTRY.values())
    sidebar = html.Div(
        [
            html.Div(
                [
                    html.H3("Runs", style={"margin": "0"}),
                    html.Button("Rescan folder", id="rescan", n_clicks=0),
                    html.Span(id="run-count", style={"color": "#666"}),
                ],
                style={"display": "flex", "gap": "12px", "alignItems": "center", "marginBottom": "8px"},
            ),
            dag.AgGrid(
                id="runs-grid",
                columnDefs=COLUMN_DEFS,
                rowData=[],
                getRowId="params.data.run_id",
                defaultColDef={"sortable": True, "resizable": True, "filter": True, "floatingFilter": True},
                dashGridOptions={
                    "rowSelection": {"mode": "multiRow", "checkboxes": True, "headerCheckbox": True},
                    "tooltipShowDelay": 300,
                },
                style={"height": "75vh"},
            ),
        ],
        style={"flex": "0 0 38%", "minWidth": "320px"},
    )
    main = html.Div(
        [
            dcc.Tabs(
                id="figure-tabs",
                value=specs[0].id,
                children=[dcc.Tab(label=s.title, value=s.id) for s in specs],
            ),
            html.P(id="figure-description", style={"color": "#555", "margin": "8px 0"}),
            html.Div(
                [
                    html.Div(
                        html.Label(
                            ["Run ", dcc.Dropdown(id="single-run", clearable=False, style={"minWidth": "320px"})],
                            style={"display": "flex", "gap": "6px", "alignItems": "center"},
                        ),
                        id="single-run-box",
                    ),
                    html.Div(id="controls", style={"display": "flex", "gap": "18px", "flexWrap": "wrap"}),
                ],
                style={"display": "flex", "gap": "18px", "flexWrap": "wrap", "alignItems": "center"},
            ),
            dcc.Loading(dcc.Graph(id="figure", config={"scrollZoom": True, "displaylogo": False})),
        ],
        style={"flex": "1 1 auto", "minWidth": "0"},
    )
    return html.Div(
        [
            html.H2("Mantid profiler dashboard", style={"margin": "0 0 12px 0"}),
            html.Div([sidebar, main], style={"display": "flex", "gap": "20px"}),
        ],
        style={"fontFamily": "system-ui, sans-serif", "padding": "16px"},
    )


def render_figure(
    store: RunStore,
    figure_id: str,
    selected_rows: list[dict] | None,
    single_run: str | None,
    param_values: list[Any],
    param_ids: list[dict],
):
    """Build the figure for the current tab, selection and controls."""
    spec = REGISTRY.get(figure_id)
    if spec is None:
        return message_figure(f"Unknown figure {figure_id!r}")
    run_ids = [row["run_id"] for row in (selected_rows or [])]
    if spec.scope == "single":
        run_ids = [single_run] if single_run in run_ids else run_ids[:1]
    if not run_ids:
        return message_figure("Select one or more runs in the table")
    # controls of a previous tab can still be on the page while the new tab's controls load
    values = {pid["name"]: value for pid, value in zip(param_ids, param_values) if pid["figure"] == spec.id}
    try:
        return spec.render(Selection(store, run_ids), values)
    except Exception as error:  # noqa: BLE001 - show the problem in the page rather than a broken app
        LOG.exception("figure %s failed", spec.id)
        return message_figure(f"{spec.title} failed: {type(error).__name__}: {error}")


def create_app(runs_dir: Path | str) -> Dash:
    store = RunStore(runs_dir)
    app = Dash(__name__, title="Mantid profiler dashboard")
    app.layout = build_layout()

    @app.callback(Output("runs-grid", "rowData"), Output("run-count", "children"), Input("rescan", "n_clicks"))
    def rescan(_n_clicks):
        rows = catalog_rows(store)
        return rows, f"{len(rows)} run(s) in {store.root}"

    @app.callback(
        Output("controls", "children"),
        Output("figure-description", "children"),
        Output("single-run-box", "style"),
        Input("figure-tabs", "value"),
    )
    def show_controls(figure_id):
        spec = REGISTRY[figure_id]
        return controls_for(spec), spec.description, {"display": "block" if spec.scope == "single" else "none"}

    @app.callback(
        Output("single-run", "options"),
        Output("single-run", "value"),
        Input("runs-grid", "selectedRows"),
        State("single-run", "value"),
    )
    def single_run_choices(selected_rows, current):
        rows = selected_rows or []
        options = [{"label": row.get("label") or row["run_id"], "value": row["run_id"]} for row in rows]
        values = [o["value"] for o in options]
        return options, (current if current in values else (values[0] if values else None))

    @app.callback(
        Output("figure", "figure"),
        Input("figure-tabs", "value"),
        Input("runs-grid", "selectedRows"),
        Input("single-run", "value"),
        Input({"type": "param", "figure": ALL, "name": ALL}, "value"),
        State({"type": "param", "figure": ALL, "name": ALL}, "id"),
    )
    def update_figure(figure_id, selected_rows, single_run, param_values, param_ids):
        if figure_id is None:
            return no_update
        return render_figure(store, figure_id, selected_rows, single_run, param_values, param_ids)

    return app
