"""Colours shared by all figures, so an algorithm or a run has the same colour everywhere."""

from __future__ import annotations

import plotly.express as px

RUN_PALETTE = px.colors.qualitative.Plotly + px.colors.qualitative.D3


def algorithm_rgb(name: str) -> tuple[int, int, int]:
    """Deterministic colour from an algorithm name (same scheme as mantidprofiler)."""
    red = sum(ord(c) for c in name[0::3]) % 255
    grn = sum(ord(c) for c in name[1::3]) % 255
    blu = sum(ord(c) for c in name[2::3]) % 255
    return red, grn, blu


def algorithm_color(name: str) -> str:
    return "rgb(%i,%i,%i)" % algorithm_rgb(name)


def relative_luminance(red: int, grn: int, blu: int) -> float:
    """WCAG 2 relative luminance of an sRGB colour with 0-255 channels."""

    def linear(channel: int) -> float:
        c = channel / 255.0
        return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4

    return 0.2126 * linear(red) + 0.7152 * linear(grn) + 0.0722 * linear(blu)


def text_color_for(rgb: tuple[int, int, int]) -> str:
    """Black or white, whichever contrasts more with the background."""
    lum = relative_luminance(*rgb)
    return "#000000" if (lum + 0.05) / 0.05 > 1.05 / (lum + 0.05) else "#ffffff"


def run_colors(run_ids: list[str]) -> dict[str, str]:
    return {run_id: RUN_PALETTE[i % len(RUN_PALETTE)] for i, run_id in enumerate(run_ids)}
