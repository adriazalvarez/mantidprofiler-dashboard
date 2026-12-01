"""The look of every figure: fonts, background, axes, hover labels. Data colours stay in ``colors.py``.

Keep the values here in step with the tokens at the top of ``app/assets/style.css``, so the figures
sit in the page without a visible seam.
"""

from __future__ import annotations

import plotly.graph_objects as go
import plotly.io as pio

FONT = 'system-ui, -apple-system, "Segoe UI", Roboto, "Helvetica Neue", Arial, sans-serif'
TEXT = "#1f2430"  # --text
MUTED = "#5f6675"  # --text-muted
GRID = "#eceef2"  # a step lighter than --border
SURFACE = "#ffffff"  # --surface

pio.templates["dashboard"] = go.layout.Template(
    layout={
        "font": {"family": FONT, "size": 13, "color": TEXT},
        "title": {"font": {"size": 15}, "x": 0, "xanchor": "left"},
        "paper_bgcolor": SURFACE,
        "plot_bgcolor": SURFACE,
        "margin": {"l": 60, "r": 24, "t": 48, "b": 48},
        "xaxis": {"gridcolor": GRID, "zerolinecolor": GRID, "linecolor": GRID, "title": {"font": {"color": MUTED}}},
        "yaxis": {"gridcolor": GRID, "zerolinecolor": GRID, "linecolor": GRID, "title": {"font": {"color": MUTED}}},
        "legend": {"font": {"color": MUTED}},
        # set both colours: by default the box takes the colour of the data and the text that of the border
        "hoverlabel": {"font": {"family": FONT, "size": 12, "color": TEXT}, "bgcolor": SURFACE, "bordercolor": MUTED},
        # click and drag pans; the mouse wheel zooms (scrollZoom in app/layout.py); box zoom is
        # still in the toolbar, and a double-click resets the view
        "dragmode": "pan",
    }
)

# plotly_white for the defaults, then our overrides on top
TEMPLATE = "plotly_white+dashboard"
