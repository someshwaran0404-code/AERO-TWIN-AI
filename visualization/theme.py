"""Shared dark theme for matplotlib figures embedded in PDF reports."""
from __future__ import annotations

import matplotlib

matplotlib.use("Agg")  # headless rendering for reports/tests

import matplotlib.pyplot as plt  # noqa: E402

from config.settings import COLORS  # noqa: E402

PALETTE = [
    COLORS["accent"], COLORS["accent2"], COLORS["warning"], COLORS["critical"],
    COLORS["sim"], "#5ad1e6", "#ffa94d", "#c3e88d",
]


def apply_report_style() -> None:
    plt.rcParams.update(
        {
            "figure.facecolor": COLORS["panel"],
            "axes.facecolor": COLORS["bg"],
            "savefig.facecolor": COLORS["panel"],
            "axes.edgecolor": COLORS["border"],
            "axes.labelcolor": COLORS["text"],
            "axes.titlecolor": COLORS["text"],
            "text.color": COLORS["text"],
            "xtick.color": COLORS["muted"],
            "ytick.color": COLORS["muted"],
            "grid.color": COLORS["border"],
            "grid.alpha": 0.45,
            "axes.grid": True,
            "grid.linestyle": "--",
            "legend.facecolor": COLORS["panel_alt"],
            "legend.edgecolor": COLORS["border"],
            "font.size": 9,
            "axes.titlesize": 10.5,
            "axes.titleweight": "bold",
            "figure.dpi": 110,
        }
    )


def new_figure(width: float = 8.4, height: float = 3.2, nrows: int = 1, ncols: int = 1, **kwargs):
    apply_report_style()
    fig, axes = plt.subplots(nrows, ncols, figsize=(width, height), **kwargs)
    return fig, axes


def style_axis(ax, title: str | None = None, xlabel: str | None = None, ylabel: str | None = None) -> None:
    if title:
        ax.set_title(title, loc="left")
    if xlabel:
        ax.set_xlabel(xlabel)
    if ylabel:
        ax.set_ylabel(ylabel)
    ax.grid(True, alpha=0.3)
