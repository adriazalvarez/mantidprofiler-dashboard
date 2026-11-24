"""Figures. Importing this package registers every figure in ``registry.REGISTRY``.

To add a figure: write a module with a function decorated by ``registry.register`` and import it
below. The order of the imports is the order of the tabs in the dashboard.
"""

from mantidprofiler_dashboard.figures import ranking, summary, timeline  # noqa: F401
from mantidprofiler_dashboard.figures.registry import REGISTRY, FigureSpec, Param, register

__all__ = ["REGISTRY", "FigureSpec", "Param", "register"]
