"""Timeline of one run: CPU, memory and disk over time above the algorithm call tree."""

from __future__ import annotations

import pandas as pd
import plotly.graph_objects as go
from plotly.subplots import make_subplots

from mantidprofiler_dashboard.analysis.stats import self_intervals
from mantidprofiler_dashboard.figures.colors import algorithm_rgb, text_color_for
from mantidprofiler_dashboard.figures.registry import Param, message_figure, register
from mantidprofiler_dashboard.figures.theme import TEMPLATE
from mantidprofiler_dashboard.store import Selection


def _lanes(algorithms: pd.DataFrame) -> tuple[pd.Series, list[str]]:
    """One lane per (thread, depth). Threads are numbered by first activity; T0 starts first."""
    first_start = algorithms.groupby("thread_id")["start"].min().sort_values()
    thread_number = {thread: i for i, thread in enumerate(first_start.index)}
    numbers = algorithms["thread_id"].map(thread_number)
    lane = "T" + numbers.astype(str) + " · " + algorithms["depth"].astype(str)
    order = (
        pd.DataFrame({"lane": lane, "t": numbers, "d": algorithms["depth"]})
        .drop_duplicates("lane")
        .sort_values(["t", "d"])["lane"]
        .tolist()
    )
    return lane, order


def _algorithm_bars(algorithms: pd.DataFrame, min_duration_s: float, show_labels: bool) -> go.Bar:
    """One horizontal bar per call, in its (thread, depth) lane, coloured by algorithm."""
    durations = algorithms["end"] - algorithms["start"]
    owners, a, b = self_intervals(algorithms)
    self_time = pd.Series(b - a).groupby(owners).sum().reindex(range(len(algorithms)), fill_value=0.0)
    parent_names = algorithms["parent"].map(algorithms.set_index("record_id")["name"]).fillna("-")
    by_start = algorithms.sort_values("start", kind="stable")
    call_number = (by_start.groupby("name").cumcount() + 1).reindex(algorithms.index)
    lane, _ = _lanes(algorithms)

    keep = (durations >= min_duration_s).to_numpy()
    shown = algorithms[keep]
    rgb = [algorithm_rgb(name) for name in shown["name"]]
    hover = (
        "<b>"
        + shown["name"]
        + " #"
        + call_number[keep].astype(str)
        + "</b><br>Duration: "
        + durations[keep].map("{:.3g} s".format)
        + "<br>Self: "
        + self_time[keep].map("{:.3g} s".format)
        + "<br>Parent: "
        + parent_names[keep]
        + "<br>"
        + lane[keep]
    )
    return go.Bar(
        y=lane[keep],
        x=durations[keep],
        base=shown["start"],
        orientation="h",
        marker={"color": ["rgb(%i,%i,%i)" % c for c in rgb], "line": {"color": "#000000", "width": 0.5}},
        text=shown["name"] if show_labels else None,
        textposition="inside",
        insidetextanchor="middle",
        textfont={"color": [text_color_for(c) for c in rgb]},
        hovertext=hover,
        hoverinfo="text",
        showlegend=False,
        width=0.9,
    )


@register(
    "timeline",
    "Timeline",
    scope="single",
    description="One run: CPU, memory and disk over time, above its algorithms with one lane per thread and "
    "call depth.",
    params=(
        Param("min_duration_s", "Hide algorithms shorter than (s)", "float", 0.0, minimum=0.0, step=0.01),
        Param("show_labels", "Show algorithm names", "bool", True),
    ),
)
def timeline(selection: Selection, min_duration_s: float, show_labels: bool) -> go.Figure:
    if len(selection) != 1:
        return message_figure("Choose one run for the timeline")
    run = selection.runs[0]
    algorithms = run.algorithms
    cpu, disk = run.cpu, run.disk
    if cpu is None and disk is None and algorithms.empty:
        return message_figure("This run has no data")

    fig = make_subplots(
        rows=3,
        cols=1,
        shared_xaxes=True,
        vertical_spacing=0.03,
        row_heights=[0.3, 0.15, 0.55],
        specs=[[{"secondary_y": True}], [{}], [{}]],
    )

    if cpu is not None:
        fig.add_trace(go.Scattergl(x=cpu["t"], y=cpu["cpu_percent"], name="CPU", mode="lines"), row=1, col=1)
        fig.add_trace(
            go.Scattergl(x=cpu["t"], y=cpu["active_threads"] * 100.0, name="Active threads", mode="lines"),
            row=1,
            col=1,
        )
        fig.add_trace(
            go.Scattergl(x=cpu["t"], y=cpu["rss_mb"] / 1024.0, name="RAM", mode="lines"),
            row=1,
            col=1,
            secondary_y=True,
        )
    if disk is not None:
        # each disk value is the average since the previous sample: draw it as steps over that interval
        for column, name in (("read_gbps", "Read"), ("write_gbps", "Write")):
            fig.add_trace(go.Scattergl(x=disk["t"], y=disk[column], name=name, line_shape="vh"), row=2, col=1)

    if cpu is not None:  # after the CPU traces: plotly leaves shapes out of subplots without traces
        fill = int(run.meta["nthreads"]) * 100
        fig.add_hrect(y0=0, y1=fill, fillcolor="#E0E0E0", line_width=0, layer="below", row=1, col=1)
    if not algorithms.empty:
        fig.add_trace(_algorithm_bars(algorithms, min_duration_s, show_labels), row=3, col=1)
        fig.update_yaxes(categoryorder="array", categoryarray=_lanes(algorithms)[1][::-1], row=3, col=1)

    fig.update_yaxes(title_text="CPU (%)", row=1, col=1, secondary_y=False)
    fig.update_yaxes(title_text="RAM (GiB)", row=1, col=1, secondary_y=True, showgrid=False)
    fig.update_yaxes(title_text="Disk (GB/s)", row=2, col=1)
    fig.update_yaxes(title_text="Thread · depth", row=3, col=1)
    fig.update_xaxes(title_text="Time (s)", row=3, col=1)
    start, end = selection.window
    if start is not None or end is not None:
        # open on the window; the whole run is still there, so double-click shows all of it again
        fig.update_xaxes(range=[start or 0.0, end if end is not None else run.meta["duration_s"]])
    fig.update_layout(
        template=TEMPLATE,
        height=900,
        hovermode="closest",
        uniformtext={"minsize": 8, "mode": "hide"},  # hide names that do not fit in their bar
        legend={"orientation": "h", "y": 1.04},
        title={"text": run.label},
        bargap=0.05,
    )
    return fig
