"""Figure registry.

A figure is a function ``build(selection, **params) -> go.Figure`` registered with ``@register``.
The spec says what the figure needs and which controls it has; the dashboard builds its tabs and
controls from the registry, so adding a figure means adding one module and importing it in
``figures/__init__.py``. Nothing in the app changes.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Callable, Literal

import plotly.graph_objects as go

from mantidprofiler_dashboard.figures.theme import TEMPLATE
from mantidprofiler_dashboard.store import Selection

Scope = Literal["single", "multi"]  # one run at a time, or any number of runs merged


@dataclass(frozen=True)
class Param:
    name: str
    label: str
    kind: Literal["int", "float", "choice", "bool"]
    default: Any
    choices: tuple[tuple[str, Any], ...] = ()  # (label, value) for kind="choice"
    minimum: float | None = None
    maximum: float | None = None
    step: float | None = None

    def coerce(self, value: Any) -> Any:
        """Convert a value from a UI control (or None) to the parameter's type."""
        if value is None or value == "":
            return self.default
        if self.kind == "bool":
            return bool(value)
        if self.kind == "int":
            return int(value)
        if self.kind == "float":
            return float(value)
        return value


@dataclass(frozen=True)
class FigureSpec:
    id: str
    title: str
    scope: Scope
    build: Callable[..., go.Figure]
    description: str = ""
    params: tuple[Param, ...] = field(default_factory=tuple)
    needs: frozenset[str] = frozenset()  # tables used: "stats", "algorithms", "cpu", "disk"

    def render(self, selection: Selection, values: dict[str, Any] | None = None) -> go.Figure:
        values = values or {}
        kwargs = {p.name: p.coerce(values.get(p.name)) for p in self.params}
        return self.build(selection, **kwargs)


REGISTRY: dict[str, FigureSpec] = {}


def register(
    id: str,  # noqa: A002
    title: str,
    scope: Scope,
    description: str = "",
    params: tuple[Param, ...] = (),
    needs: tuple[str, ...] = (),
):
    def decorator(func: Callable[..., go.Figure]) -> Callable[..., go.Figure]:
        if id in REGISTRY:
            raise ValueError(f"figure id {id!r} registered twice")
        REGISTRY[id] = FigureSpec(id, title, scope, func, description, tuple(params), frozenset(needs))
        return func

    return decorator


def message_figure(text: str) -> go.Figure:
    """An empty figure showing a message, for empty selections and missing data."""
    fig = go.Figure()
    fig.add_annotation(text=text, showarrow=False, xref="paper", yref="paper", x=0.5, y=0.5, font={"size": 16})
    fig.update_xaxes(visible=False)
    fig.update_yaxes(visible=False)
    fig.update_layout(template=TEMPLATE, height=300)
    return fig
