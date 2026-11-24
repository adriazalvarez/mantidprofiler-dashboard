"""Where does the time go: algorithms ranked by merged time, split by the run it comes from."""

from __future__ import annotations

import numpy as np
import plotly.graph_objects as go

from mantidprofiler_dashboard.figures.colors import run_colors
from mantidprofiler_dashboard.figures.registry import Param, message_figure, register
from mantidprofiler_dashboard.figures.theme import TEMPLATE
from mantidprofiler_dashboard.store import Selection

METRICS = {"self_s": "Self time", "total_s": "Total time (children included)"}


@register(
    "ranking",
    "Time ranking",
    scope="multi",
    description="Algorithms ranked by time over the selected runs. Bars are split by run; the line is the "
    "cumulative share of the selection's time.",
    params=(
        Param("metric", "Time", "choice", "self_s", choices=tuple((v, k) for k, v in METRICS.items())),
        Param("top_n", "Top algorithms", "int", 25, minimum=1, maximum=500, step=1),
        Param("split_by_run", "Split bars by run", "bool", True),
    ),
    needs=("stats",),
)
def ranking(selection: Selection, metric: str, top_n: int, split_by_run: bool) -> go.Figure:
    merged = selection.merged
    if merged.empty:
        return message_figure("No algorithm records in the selected runs")

    ranked = merged.sort_values(metric, ascending=False)
    grand_total = ranked[metric].sum()
    top = ranked.head(top_n)
    names = top["algorithm"].tolist()[::-1]  # largest at the top of a horizontal bar chart
    cumulative = (ranked[metric].cumsum() / grand_total * 100.0).head(top_n).tolist()[::-1]

    fig = go.Figure()
    per_run = selection.stats
    if split_by_run and len(selection) > 1:
        colors = run_colors(selection.run_ids)
        for run in selection.runs:
            values = per_run[per_run["run_id"] == run.run_id].set_index("algorithm")[metric]
            values = values.reindex(names).fillna(0.0)
            fig.add_bar(
                y=names,
                x=values.to_numpy(),
                orientation="h",
                name=run.label,
                marker_color=colors[run.run_id],
                customdata=np.column_stack([values.to_numpy() / grand_total * 100.0]),
                hovertemplate="%{y}<br>" + run.label + ": %{x:.3g} s (%{customdata[0]:.1f}% of selection)"
                "<extra></extra>",
            )
    else:
        fig.add_bar(
            y=names,
            x=top[metric].to_numpy()[::-1],
            orientation="h",
            name=METRICS[metric],
            marker_color="#4C78A8",
            customdata=np.column_stack([top["calls"].to_numpy()[::-1], top["n_runs"].to_numpy()[::-1]]),
            hovertemplate="%{y}<br>%{x:.3g} s<br>%{customdata[0]} calls in %{customdata[1]} run(s)<extra></extra>",
        )

    fig.add_scatter(
        y=names,
        x=cumulative,
        xaxis="x2",
        mode="lines+markers",
        name="Cumulative share",
        line={"color": "#E45756"},
        hovertemplate="%{y}: top algorithms down to here = %{x:.1f}% of time<extra></extra>",
    )
    fig.update_layout(
        barmode="stack",
        template=TEMPLATE,
        height=max(400, 22 * len(names) + 160),
        xaxis={"title": {"text": METRICS[metric] + " (s)"}},
        xaxis2={"title": {"text": "Cumulative share (%)"}, "overlaying": "x", "side": "top", "range": [0, 100]},
        yaxis={"automargin": True},
        legend={"orientation": "h", "y": -0.08},
        margin={"t": 60},
    )
    return fig
