"""Figures of the compare page: run sets against a baseline run set.

Every figure has one column per run set, in the order given, named by ``labels`` (``<br>`` breaks lines);
``baseline`` is the position of the baseline run set. A script has the same colour in every figure.
"""

from __future__ import annotations

from pathlib import PurePosixPath

import numpy as np
import pandas as pd
import plotly.graph_objects as go
from plotly.colors import sample_colorscale
from plotly.subplots import make_subplots

from mantidprofiler_dashboard.analysis.compare import REPEATS_DISAGREE
from mantidprofiler_dashboard.figures.theme import MUTED, TEMPLATE

# one colour per script, in this order; a validated categorical palette (colour-blind safe on white)
SCRIPT_COLORS = ["#257de0", "#f47230", "#00b894", "#f2a600", "#ee7fac", "#008a17", "#6a4ce2", "#ec4647"]
OTHER = "rgba(95, 102, 117, 0.6)"  # --text-muted: points of every script when there are too many to colour
SLOT_WIDTH = 0.6  # the scripts of a run set share this much of its column, each at its own offset

FASTER, UNCHANGED, SLOWER = "#006837", "#f3ebc0", "#d73027"
CHANGE_COLORS = [[0.0, SLOWER], [0.5, UNCHANGED], [1.0, FASTER]]  # time saved, from -CHANGE_SCALE to +CHANGE_SCALE
CHANGE_SCALE = 10.0  # percent
MEASURE_COLORS = {"Total time": "#257de0", "CPU work": "#6a4ce2"}


def describe(change: float, more: str = "slower", less: str = "faster") -> str:
    """A change against the baseline in words: ``12.3% slower``, ``4.0% faster``; ``more`` and ``less``
    name an increase and a decrease."""
    if np.isnan(change):
        return "no scripts in common with the baseline"
    if abs(change) < 0.0005:
        return "no change"
    return f"{abs(change) * 100:.1f}% {more if change > 0 else less}"


def saved(change):
    """Time saved against the baseline, in percent, from a change in time (``ratio - 1``): faster is positive."""
    return -change * 100


def change_color(change: float) -> tuple[str, str]:
    """The fill of a change in time (``ratio - 1``) on the ``CHANGE_COLORS`` scale, as the Overall change bars
    have it, and a text colour that reads on it."""
    position = (np.clip(saved(change), -CHANGE_SCALE, CHANGE_SCALE) / CHANGE_SCALE + 1) / 2
    fill = sample_colorscale(CHANGE_COLORS, [position])[0]
    red, green, blue = (float(v) for v in fill[fill.index("(") + 1 : -1].split(","))
    luminance = 0.2126 * red + 0.7152 * green + 0.0722 * blue
    return fill, "#ffffff" if luminance < 140 else "#1f2430"


def script_names(scripts: list[str]) -> dict[str, str]:
    """Legend names: a system test's class name (``Module.Class``: after the last dot), or a ``.py`` script's
    file name without its folder and ``.py``, when no two scripts share it; else the whole name."""
    short = {
        script: PurePosixPath(script).stem if script.endswith(".py") else script.rsplit(".", 1)[-1]
        for script in scripts
    }
    clash = {name for name in short.values() if list(short.values()).count(name) > 1}
    return {script: script if name in clash else name for script, name in short.items()}


def _in_columns(values: pd.DataFrame, run_sets: list[tuple[str, str]]) -> pd.DataFrame:
    """The rows of ``values`` from ``run_sets``, with ``column``: the position of their run set."""
    columns = {pair: i for i, pair in enumerate(run_sets)}
    column = [columns.get(pair) for pair in zip(values["session"], values["runner_image"])]
    return values.assign(column=column).dropna(subset=["column"]).astype({"column": int})


def _script_colors(scripts: list[str]) -> dict[str, str]:
    """A colour per script, in the order of their names; all ``OTHER`` when there are too many to colour."""
    ordered = sorted(scripts)
    if len(ordered) > len(SCRIPT_COLORS):
        return dict.fromkeys(ordered, OTHER)
    return dict(zip(ordered, SCRIPT_COLORS))


def _script_points(fig: go.Figure, values: pd.DataFrame, y: str, text, symbol=None, error=None, **where) -> None:
    """One trace of points per script of ``values`` (with ``column``), at its script's colour and offset.
    ``error``: the columns of ``values`` holding each point's error bar above and below it, if any."""
    scripts = sorted(values["script"].unique())
    colors = _script_colors(scripts)
    colored = len(scripts) <= len(SCRIPT_COLORS)
    names = script_names(scripts)
    offsets = np.linspace(-SLOT_WIDTH / 2, SLOT_WIDTH / 2, len(scripts)) if len(scripts) > 1 else [0.0]
    for i, script in enumerate(scripts):
        own = values[values["script"] == script]
        bars = None
        if error and (own[list(error)] > 0).to_numpy().any():
            bars = {
                "type": "data",
                "symmetric": False,
                "array": own[error[0]],
                "arrayminus": own[error[1]],
                "color": colors[script],
                "thickness": 1.5,
                "width": 3,
            }
        fig.add_trace(
            go.Scatter(
                x=own["column"] + offsets[i],
                y=own[y],
                error_y=bars,
                mode="markers",
                name=names[script],
                legendgroup=script,
                marker={
                    "size": 9,
                    "color": colors[script],
                    "symbol": symbol(own) if symbol else "circle",
                    "line": {"color": "white", "width": 1},
                },
                text=[text(row) for row in own.itertuples(index=False)],
                hovertemplate="%{text}<extra></extra>",
                showlegend=colored,
            ),
            **where,
        )


def _finish(fig: go.Figure, labels: list[str], baseline: int, height: int) -> go.Figure:
    """The look shared by the compare figures: run set names under the columns, legend on top."""
    ticks = [f"{label}<br><b>(baseline)</b>" if i == baseline else label for i, label in enumerate(labels)]
    fig.update_layout(
        template=TEMPLATE,
        height=height,
        margin={"l": 72, "r": 24, "t": 24, "b": 24},
        legend={"orientation": "h", "x": 0, "y": 1.02, "xanchor": "left", "yanchor": "bottom"},
    )
    fig.update_xaxes(
        tickvals=list(range(len(labels))),
        ticktext=ticks,
        tickangle=0,
        range=[-0.5, len(labels) - 0.5],
        showgrid=False,
        zeroline=False,
    )
    fig.update_yaxes(zeroline=True, zerolinecolor=MUTED, zerolinewidth=1)
    return fig


def overall_change_figure(ratios: pd.DataFrame, change: pd.DataFrame, labels: list[str], baseline: int) -> go.Figure:
    """Time saved against the baseline (``saved``), so faster is up, in two panels:

    - Top: one point per ratio (``ratios``), coloured by script, with a bar from its slowest to its fastest
      repeat when they differ.
    - Bottom: one bar per row of ``change`` (``overall_change``), coloured from red (slower) to green (faster).
    """
    run_sets = list(zip(change["session"], change["runner_image"]))
    fig = make_subplots(rows=2, cols=1, shared_xaxes=True, row_heights=[0.68, 0.32], vertical_spacing=0.06)
    points = _in_columns(ratios, run_sets).assign(
        saved=lambda r: saved(r["ratio"] - 1),
        above=lambda r: saved(r["ratio_min"] - 1) - r["saved"],  # up to the fastest repeat
        below=lambda r: r["saved"] - saved(r["ratio_max"] - 1),  # down to the slowest repeat
    )

    def text(r) -> str:
        repeats = f", repeats {r.min_s:.2f}-{r.max_s:.2f} s" if r.max_s > r.min_s else ""
        time = f"{r.time_s:.2f} s ({r.time_source}){repeats}"
        return f"{r.script}<br>{labels[r.column]}<br>{time}: {describe(r.ratio - 1)}"

    _script_points(fig, points, "saved", text, error=("above", "below"), row=1, col=1)
    fig.add_trace(
        go.Bar(
            x=list(range(len(change))),
            y=saved(change["change"].fillna(0)),
            width=0.5,
            marker={
                "color": saved(change["change"].fillna(0)),
                "colorscale": CHANGE_COLORS,
                "cmin": -CHANGE_SCALE,
                "cmax": CHANGE_SCALE,
                "line": {"color": MUTED, "width": 1},
            },
            text=[describe(c) for c in change["change"]],
            textposition="outside",
            cliponaxis=False,
            customdata=np.column_stack([labels, change["n_scripts"], change["n_values"]]),
            hovertemplate="%{customdata[0]}<br>%{text}<br>geometric mean over %{customdata[1]} scripts "
            "(%{customdata[2]} times)<extra></extra>",
            showlegend=False,
        ),
        row=2,
        col=1,
    )
    _finish(fig, labels, baseline, height=660)
    fig.update_xaxes(showticklabels=False, row=1, col=1)
    fig.update_yaxes(ticksuffix="%")
    fig.update_yaxes(title="Time saved, each script (%)", row=1, col=1)
    reach = max(2.0, 1.6 * float(np.nanmax(np.abs(change["change"].to_numpy() * 100), initial=0)))
    fig.update_yaxes(title="Time saved, overall (%)", range=[-reach, reach], row=2, col=1)
    return fig


def peak_memory_figure(
    peaks: pd.DataFrame, run_sets: list[tuple[str, str]], labels: list[str], baseline: int
) -> go.Figure:
    """Peak memory of each script (``peak_memory``) in each run set, in GB: one point per script, the mean of
    its repeats, with a bar from the smallest to the largest repeat. More is up; the hover gives the change
    against the baseline."""
    fig = go.Figure()
    points = _in_columns(peaks, run_sets).assign(
        peak_gb=lambda p: p["peak_mb"] / 1024,
        above=lambda p: (p["max_mb"] - p["peak_mb"]) / 1024,
        below=lambda p: (p["peak_mb"] - p["min_mb"]) / 1024,
    )

    def text(p) -> str:
        repeats = f", repeats {p.min_mb / 1024:.2f}-{p.max_mb / 1024:.2f} GB" if p.max_mb > p.min_mb else ""
        change = "baseline" if p.column == baseline else describe(p.change, more="more", less="less")
        if np.isnan(p.change):
            change = "the baseline has no peak memory for it"
        return f"{p.script}<br>{labels[p.column]}<br>{p.peak_gb:.2f} GB ({p.n_runs} runs{repeats}): {change}"

    _script_points(fig, points, "peak_gb", text, error=("above", "below"))
    _finish(fig, labels, baseline, height=560)
    fig.update_yaxes(title="Peak memory, each script (GB)", rangemode="tozero")
    return fig


def seconds_figure(times: pd.DataFrame, run_sets: list[tuple[str, str]], labels: list[str], baseline: int) -> go.Figure:
    """One stacked bar per run set: the times of its scripts (``time_s`` of ``times``, one row per run set and
    script), each a segment in its script's colour, with the total on top."""
    values = _in_columns(times, run_sets)
    scripts = sorted(values["script"].unique())
    colors, names = _script_colors(scripts), script_names(scripts)
    fig = go.Figure()
    for script in scripts:
        own = values[values["script"] == script]
        fig.add_trace(
            go.Bar(
                x=own["column"],
                y=own["time_s"],
                name=names[script],
                width=0.5,
                marker={"color": colors[script], "line": {"color": "white", "width": 1}},
                customdata=[
                    f"{script}<br>{labels[c]}<br>{t:.2f} s ({source})"
                    for c, t, source in zip(own["column"], own["time_s"], own["time_source"])
                ],
                hovertemplate="%{customdata}<extra></extra>",
                showlegend=len(scripts) <= len(SCRIPT_COLORS),
            )
        )
    total = values.groupby("column")["time_s"].sum().reindex(range(len(run_sets)), fill_value=0.0)
    fig.add_trace(
        go.Scatter(
            x=list(total.index),
            y=total,
            mode="text",
            text=[f"{t:.1f} s" for t in total],
            textposition="top center",
            hoverinfo="skip",
            showlegend=False,
        )
    )
    _finish(fig, labels, baseline, height=560)
    fig.update_layout(barmode="stack")
    fig.update_yaxes(title="Time (s)", range=[0, 1.12 * max(float(total.max()), 1e-9)])
    return fig


def totals_figure(totals: pd.DataFrame, labels: list[str], baseline: int) -> go.Figure:
    """For each row of ``totals`` (``totals``), two bars: the change of total time and of CPU work against the
    baseline, in percent of the baseline's sums over the same scripts. More is up."""
    measures = {
        "Total time": ("time_s", "baseline_time_s", "n_time_scripts", "s"),
        "CPU work": ("cpu_core_s", "baseline_cpu_core_s", "n_cpu_scripts", "core-s"),
    }
    fig = go.Figure()
    reach = 2.0
    for name, (own, base, n, unit) in measures.items():
        with np.errstate(divide="ignore", invalid="ignore"):
            change = np.where(totals[base] > 0, totals[own] / totals[base] - 1, np.nan)
        reach = max(reach, 1.4 * float(np.nanmax(np.abs(change * 100), initial=0)))
        fig.add_trace(
            go.Bar(
                x=list(range(len(totals))),
                y=np.nan_to_num(change) * 100,
                name=name,
                marker={"color": MEASURE_COLORS[name]},
                text=[describe(c, "more", "less") if not np.isnan(c) else "no data" for c in change],
                textposition="outside",
                cliponaxis=False,
                customdata=[
                    f"{label}<br>{name}: {a:.1f} {unit} against {b:.1f} {unit}, over {k} scripts"
                    for label, a, b, k in zip(labels, totals[own], totals[base], totals[n])
                ],
                hovertemplate="%{customdata}<br>%{text}<extra></extra>",
            )
        )
    _finish(fig, labels, baseline, height=520)
    fig.update_layout(barmode="group", bargap=0.35, bargroupgap=0.1)
    fig.update_yaxes(title="Change against the baseline (%)", ticksuffix="%", range=[-reach, reach])
    return fig


def repeat_health_figure(
    summary: pd.DataFrame, run_sets: list[tuple[str, str]], labels: list[str], baseline: int
) -> go.Figure:
    """One point per script of each run set (``summarise_repeats``): the spread of its repeats, coloured by
    script; a cross where some repeats failed. A dashed line marks ``REPEATS_DISAGREE``."""
    points = _in_columns(summary.dropna(subset=["spread"]), run_sets).assign(spread_pct=lambda s: s["spread"] * 100)
    fig = go.Figure()
    _script_points(
        fig,
        points,
        "spread_pct",
        lambda r: f"{r.script}<br>{labels[r.column]}<br>spread {r.spread * 100:.1f}% of {r.mean_s:.2f} s, "
        f"{r.n_ok} repeats" + (f", {r.n_failed} failed" if r.n_failed else ""),
        symbol=lambda own: ["x" if n else "circle" for n in own["n_failed"]],
    )
    fig.add_hline(
        y=REPEATS_DISAGREE * 100,
        line={"color": SLOWER, "dash": "dash", "width": 1},
        annotation_text="repeats disagree",
        annotation_position="top right",
        annotation_font_color=SLOWER,
    )
    _finish(fig, labels, baseline, height=520)
    top = (
        max(REPEATS_DISAGREE * 150, 1.2 * float(points["spread_pct"].max())) if len(points) else REPEATS_DISAGREE * 150
    )
    fig.update_yaxes(title="Repeat spread, (max − min) / mean (%)", ticksuffix="%", range=[0, top])
    return fig
