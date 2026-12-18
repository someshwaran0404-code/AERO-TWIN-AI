"""Report-ready static figures (matplotlib, Agg backend).

Every figure is tagged SIMULATED / CALCULATED / MEASURED according to the data
it displays; nothing here invents values.
"""
from __future__ import annotations

from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from visualization.theme import PALETTE, new_figure, style_axis


def _save(fig, path: str | Path) -> Path:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fig.tight_layout()
    fig.savefig(path, bbox_inches="tight")
    import matplotlib.pyplot as plt

    plt.close(fig)
    return path


def plot_simulation_history(log: pd.DataFrame, path: str | Path) -> Path:
    """Four-panel SIMULATED time history: thrust, EGT, fuel flow and health index."""
    fig, axes = new_figure(9.2, 5.0, nrows=2, ncols=2)
    if log is None or log.empty:
        for ax in axes.ravel():
            ax.text(0.5, 0.5, "No simulation history recorded", ha="center", va="center", transform=ax.transAxes)
            ax.set_axis_off()
        return _save(fig, path)
    t = log["time_s"].to_numpy(dtype=float)
    ax = axes[0, 0]
    ax.plot(t, log["thrust_kn"], color=PALETTE[0], lw=1.6)
    style_axis(ax, "Net thrust (SIMULATED)", "time [s]", "thrust [kN]")
    ax = axes[0, 1]
    ax.plot(t, log["egt_k"], color=PALETTE[2], lw=1.6, label="EGT")
    ax.plot(t, log["t4_k"], color=PALETTE[3], lw=1.2, ls="--", label="T4")
    style_axis(ax, "Temperatures (SIMULATED)", "time [s]", "temperature [K]")
    ax.legend(loc="best", fontsize=8)
    ax = axes[1, 0]
    ax.plot(t, log["fuel_flow_kg_s"], color=PALETTE[1], lw=1.6)
    style_axis(ax, "Fuel flow (SIMULATED)", "time [s]", "fuel flow [kg/s]")
    ax = axes[1, 1]
    ax.plot(t, log["health_index"], color=PALETTE[4], lw=1.6)
    ax.axhline(92, color=PALETTE[2], ls=":", lw=1.0)
    ax.axhline(70, color=PALETTE[3], ls=":", lw=1.0)
    ax.set_ylim(0, 105)
    style_axis(ax, "Twin health index (CALCULATED)", "time [s]", "health index [%]")
    fig.suptitle("Simulation time history - SIMULATED data (not real engine measurements)", fontsize=11, fontweight="bold")
    return _save(fig, path)


def plot_fault_sweep(rows: list[dict[str, Any]], path: str | Path) -> Path:
    """Fault severity sweep: health index, EGT change and TSFC change vs severity."""
    fig, axes = new_figure(9.2, 3.1, nrows=1, ncols=3)
    if not rows:
        for ax in axes:
            ax.text(0.5, 0.5, "No sweep data", ha="center", va="center", transform=ax.transAxes)
            ax.set_axis_off()
        return _save(fig, path)
    frame = pd.DataFrame(rows)
    for idx, (col, ylabel, title) in enumerate(
        [("health_index", "health index [%]", "Health index (CALCULATED)"),
         ("egt_delta_k", "EGT change [K]", "EGT change vs healthy (CALCULATED)"),
         ("tsfc_delta_pct", "TSFC change [%]", "TSFC change vs healthy (CALCULATED)")]
    ):
        ax = axes[idx]
        for i, (fault, group) in enumerate(frame.groupby("fault_label", sort=False)):
            group = group.sort_values("severity")
            ax.plot(group["severity"] * 100.0, group[col], marker="o", ms=3, lw=1.5, color=PALETTE[i % len(PALETTE)], label=str(fault))
        style_axis(ax, title, "fault severity [%]", ylabel)
    axes[-1].legend(loc="best", fontsize=7, frameon=False)
    fig.suptitle("Fault severity sweep at fixed operating point - SIMULATED / CALCULATED", fontsize=11, fontweight="bold")
    return _save(fig, path)


def plot_rul_predictions(pred_df: pd.DataFrame, path: str | Path, subset_id: str = "", model_label: str = "") -> Path:
    """Predicted vs official RUL for the NASA test engines (last recorded cycle)."""
    fig, axes = new_figure(9.2, 3.3, nrows=1, ncols=2)
    if pred_df is None or pred_df.empty:
        for ax in axes:
            ax.text(0.5, 0.5, "No test predictions available", ha="center", va="center", transform=ax.transAxes)
            ax.set_axis_off()
        return _save(fig, path)
    ax = axes[0]
    ax.scatter(pred_df["rul_true"], pred_df["rul_pred"], s=16, color=PALETTE[0], alpha=0.8, edgecolors="none")
    lim = float(max(pred_df["rul_true"].max(), pred_df["rul_pred"].max())) * 1.05
    ax.plot([0, lim], [0, lim], color=PALETTE[2], ls="--", lw=1.1)
    style_axis(ax, f"{subset_id} test engines: predicted vs official RUL", "official RUL [cycles]", "predicted RUL [cycles]")
    ax = axes[1]
    order = pred_df.sort_values("error").reset_index(drop=True)
    colors = [PALETTE[3] if e > 0 else PALETTE[1] for e in order["error"]]
    ax.bar(np.arange(len(order)), order["error"], color=colors, width=0.8)
    ax.axhline(0, color=PALETTE[2], lw=0.8)
    style_axis(ax, "Prediction error (late > 0 > early)", "engines sorted by error", "error [cycles]")
    fig.suptitle(f"AI-PREDICTED RUL ({model_label}) vs MEASURED official NASA test RUL", fontsize=11, fontweight="bold")
    return _save(fig, path)


def plot_sensor_history(
    frame: pd.DataFrame, columns: list[str], labels: dict[str, str] | None = None, path: str | Path = "sensor.png",
    title: str = "Sensor history", cycle_column: str | None = "cycle",
) -> Path:
    """Small multiples of raw sensor channels vs cycle for one engine."""
    columns = [c for c in columns if c in frame.columns][:6]
    if not columns:
        fig, ax = new_figure(6.0, 2.0)
        ax.text(0.5, 0.5, "No channels selected", ha="center", va="center", transform=ax.transAxes)
        ax.set_axis_off()
        return _save(fig, path)
    n = len(columns)
    ncols = 2 if n > 1 else 1
    nrows = int(np.ceil(n / ncols))
    fig, axes = new_figure(9.2, 1.9 * nrows + 0.4, nrows=nrows, ncols=ncols, squeeze=False)
    x = frame[cycle_column] if cycle_column and cycle_column in frame.columns else np.arange(len(frame))
    flat = axes.ravel()
    for i, col in enumerate(columns):
        ax = flat[i]
        ax.plot(x, frame[col], color=PALETTE[i % len(PALETTE)], lw=1.2)
        style_axis(ax, labels.get(col, col) if labels else col, "cycle" if cycle_column else None, None)
    for j in range(n, len(flat)):
        flat[j].set_axis_off()
    fig.suptitle(title, fontsize=11, fontweight="bold")
    return _save(fig, path)


def plot_sensor_correlation(frame: pd.DataFrame, columns: list[str], path: str | Path) -> Path:
    """Correlation matrix heat-map for selected numeric channels."""
    columns = [c for c in columns if c in frame.columns]
    fig, ax = new_figure(5.2, 4.4)
    if len(columns) < 2:
        ax.text(0.5, 0.5, "Select at least two numeric channels", ha="center", va="center", transform=ax.transAxes)
        ax.set_axis_off()
        return _save(fig, path)
    corr = frame[columns].apply(pd.to_numeric, errors="coerce").corr()
    im = ax.imshow(corr.to_numpy(), cmap="RdBu_r", vmin=-1, vmax=1)
    ax.set_xticks(range(len(columns)))
    ax.set_yticks(range(len(columns)))
    ax.set_xticklabels(columns, rotation=45, ha="right", fontsize=8)
    ax.set_yticklabels(columns, fontsize=8)
    ax.grid(False)
    fig.colorbar(im, ax=ax, fraction=0.046, pad=0.04)
    ax.set_title("Channel correlation (MEASURED / uploaded data)", loc="left")
    return _save(fig, path)
