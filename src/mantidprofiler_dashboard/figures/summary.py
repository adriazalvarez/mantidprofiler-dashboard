"""Per-algorithm summaries of the merged selection: time bubbles and bottlenecks."""

from __future__ import annotations

import numpy as np
import plotly.graph_objects as go

from mantidprofiler_dashboard.figures.colors import algorithm_color
from mantidprofiler_dashboard.figures.registry import Param, message_figure, register
from mantidprofiler_dashboard.figures.theme import TEMPLATE
from mantidprofiler_dashboard.store import Selection


@register(
    "bubbles",
    "Time summary",
    scope="multi",
    description="One bubble per algorithm over the selected runs: number of calls against mean time per call; "
    "bubble area is self time.",
    params=(Param("log_x", "Log scale for calls", "bool", False),),
)
def bubbles(selection: Selection, log_x: bool, max_bubble_px: int = 60) -> go.Figure:
    m = selection.merged
    if m.empty:
        return message_figure("No algorithm records in the selected runs")
    m = m.sort_values("self_s", ascending=False)  # small bubbles drawn on top of large ones
    total = m["self_s"].sum()
    fig = go.Figure(
        go.Scatter(
            x=m["calls"],
            y=m["mean_call_s"],
            mode="markers",
            text=m["algorithm"],
            marker={
                "size": m["self_s"],
                "sizemode": "area",
                "sizeref": 2.0 * max(m["self_s"].max(), 1e-9) / max_bubble_px**2,
                "sizemin": 4,
                "color": [algorithm_color(n) for n in m["algorithm"]],
                "line": {"color": "#000000", "width": 1},
            },
            customdata=np.column_stack([m["total_s"], m["self_s"], m["self_s"] / total * 100.0, m["n_runs"]]),
            hovertemplate="<b>%{text}</b><br>Calls: %{x}<br>Mean per call: %{y:.3g} s<br>"
            "Total: %{customdata[0]:.3g} s<br>Self: %{customdata[1]:.3g} s (%{customdata[2]:.1f}%)<br>"
            "In %{customdata[3]} run(s)<extra></extra>",
        )
    )
    fig.update_layout(
        template=TEMPLATE,
        height=650,
        xaxis={"title": {"text": "Number of calls"}, "type": "log" if log_x else "linear"},
        yaxis={"title": {"text": "Mean time per call (s)"}, "type": "log"},
    )
    return fig


@register(
    "bottlenecks",
    "Bottlenecks",
    scope="multi",
    description="Self time against CPU utilisation over the selected runs. Long self time with low utilisation "
    "(bottom right) is the first place to look; colour shows disk throughput during the self time.",
    params=(
        Param("min_self_s", "Hide algorithms with self time below (s)", "float", 0.0, minimum=0.0, step=0.01),
        Param("disk_decades", "Disk colour range (decades below max)", "int", 4, minimum=1, maximum=10, step=1),
    ),
)
def bottlenecks(selection: Selection, min_self_s: float, disk_decades: int, max_marker_px: int = 40) -> go.Figure:
    m = selection.merged
    if m.empty:
        return message_figure("No algorithm records in the selected runs")
    m = m[(m["self_s"] > max(min_self_s, 0.0)) & m["cpu_utilisation"].notna()]
    if m.empty:
        return message_figure("No algorithms with CPU data and enough self time")
    m = m.sort_values("calls", ascending=False)

    # Log colour scale for disk throughput: colour by log10 and label the colour bar with real values.
    # Below max / 10**disk_decades counts as no disk, so noise does not stretch the scale.
    disk = m["disk_gbps"].fillna(0.0).to_numpy()
    top = disk.max() if disk.max() > 0 else 1.0
    floor = top / 10.0**disk_decades
    log_disk = np.log10(np.maximum(disk, floor))
    lo, hi = int(np.floor(np.log10(floor))), int(np.ceil(np.log10(top)))
    hi = max(hi, lo + 1)
    decades = list(range(lo, hi + 1))
    has_disk = bool(m["disk_observed_s"].notna().any())  # False when no selected run has a disk log

    fig = go.Figure(
        go.Scatter(
            x=m["self_s"],
            y=m["cpu_utilisation"] * 100.0,
            mode="markers",
            text=m["algorithm"],
            marker={
                "size": m["calls"],
                "sizemode": "area",
                "sizeref": 2.0 * m["calls"].max() / max_marker_px**2,
                "sizemin": 6,
                "color": log_disk if has_disk else "#B0B0B0",
                "cmin": lo,
                "cmax": hi,
                "colorscale": "Inferno",
                "showscale": has_disk,
                "colorbar": {
                    "title": {"text": "Disk (GB/s)"},
                    "tickvals": decades,
                    "ticktext": ["%g" % 10.0**d for d in decades],
                },
                "line": {"color": "#000000", "width": 1},
            },
            customdata=np.column_stack([m["calls"], m["cores_used"], disk, m["n_runs"]]),
            hovertemplate="<b>%{text}</b><br>Self time: %{x:.3g} s<br>CPU utilisation: %{y:.1f}% "
            "(%{customdata[1]:.2f} cores)<br>Disk: "
            + ("%{customdata[2]:.3g} GB/s" if has_disk else "no log")
            + "<br>Calls: %{customdata[0]} "
            "in %{customdata[3]} run(s)<extra></extra>",
        )
    )
    fill = selection.fill_factor
    if fill is not None:
        fig.add_hline(
            y=fill * 100.0,
            line={"color": "#808080", "dash": "dash", "width": 1},
            annotation_text="Selection fill factor: %.1f%%" % (fill * 100.0),
            annotation_position="top right",
        )
    fig.update_layout(
        template=TEMPLATE,
        height=650,
        xaxis={"title": {"text": "Self time (s)"}, "type": "log"},
        yaxis={
            "title": {"text": "CPU utilisation during self time (% of available cores)"},
            "range": [0, max(105.0, m["cpu_utilisation"].max() * 105.0)],
        },
    )
    return fig
