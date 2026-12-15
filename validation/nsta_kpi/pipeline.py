"""One-command maturity level 5 validation pipeline for OGIM KPI soft-sensing."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from sklearn.ensemble import HistGradientBoostingRegressor

from .conformal import ConformalRegressor
from .download import download_pprs, load_cached
from .evaluate import evaluate_panel, temporal_split_mask
from .features import FEATURE_COLS, TARGET_COL, prepare_field_panel, select_active_fields

REPO_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_DATA = REPO_ROOT / "data" / "nsta_pprs"
DEFAULT_RESULTS = REPO_ROOT / "results" / "nsta_kpi"


def _plot_parity(y_true, y_pred, path: Path, title: str) -> None:
    fig, ax = plt.subplots(figsize=(5.2, 5.0))
    ax.scatter(y_true, y_pred, s=8, alpha=0.35, c="#1f4e79")
    lims = [
        float(min(np.min(y_true), np.min(y_pred))),
        float(max(np.max(y_true), np.max(y_pred))),
    ]
    ax.plot(lims, lims, "--", color="#b85c38", lw=1.2, label="y = x")
    ax.set_xlabel("Observed oil rate (mb/d)")
    ax.set_ylabel("Soft-sensor prediction (mb/d)")
    ax.set_title(title)
    ax.legend(frameon=False)
    fig.tight_layout()
    fig.savefig(path, dpi=160)
    plt.close(fig)


def _plot_coverage(y_true, yhat, lo, hi, path: Path, title: str, max_points: int = 250) -> None:
    idx = np.arange(len(y_true))
    if len(idx) > max_points:
        # evenly subsample for readability
        idx = np.linspace(0, len(y_true) - 1, max_points).astype(int)
    fig, ax = plt.subplots(figsize=(7.2, 3.6))
    ax.fill_between(np.arange(len(idx)), lo[idx], hi[idx], color="#9eb6ce", alpha=0.55, label="90% PI")
    ax.plot(np.arange(len(idx)), y_true[idx], color="#1f4e79", lw=1.0, label="Observed")
    ax.plot(np.arange(len(idx)), yhat[idx], color="#b85c38", lw=1.0, label="Predicted")
    ax.set_xlabel("Held-out sample index (subsampled)")
    ax.set_ylabel("Oil rate (mb/d)")
    ax.set_title(title)
    ax.legend(frameon=False, ncol=3)
    fig.tight_layout()
    fig.savefig(path, dpi=160)
    plt.close(fig)


def _plot_lofo_bars(lofo_rows: list[dict[str, Any]], path: Path) -> None:
    if not lofo_rows:
        return
    df = pd.DataFrame(lofo_rows).sort_values("point_mae")
    fig, ax = plt.subplots(figsize=(7.2, 3.8))
    y = np.arange(len(df))
    ax.barh(y - 0.18, df["persistence_mae"], height=0.35, color="#8c8c8c", label="Persistence MAE")
    ax.barh(y + 0.18, df["point_mae"], height=0.35, color="#1f4e79", label="OGIM conformal HGB MAE")
    ax.set_yticks(y)
    ax.set_yticklabels(df["field"])
    ax.set_xlabel("MAE (mb/d) on held-out field")
    ax.set_title("Leave-one-field-out soft-sensor error")
    ax.legend(frameon=False)
    fig.tight_layout()
    fig.savefig(path, dpi=160)
    plt.close(fig)


def _plot_alarm_calibration(results: dict[str, Any], path: Path) -> None:
    names = []
    rates = []
    for name, block in results["temporal_test"].items():
        conf = block.get("conformal") or block.get("conformal_like")
        if not conf:
            continue
        names.append(name)
        rates.append(conf["alarm_rate"])
    fig, ax = plt.subplots(figsize=(5.6, 3.6))
    ax.bar(names, rates, color=["#8c8c8c", "#5b7c99", "#1f4e79"][: len(names)])
    ax.axhline(results["alpha"], color="#b85c38", ls="--", label=f"nominal α={results['alpha']}")
    ax.set_ylabel("Alarm rate (outside PI)")
    ax.set_title("Conformal false-alarm rate on temporal test")
    ax.legend(frameon=False)
    fig.tight_layout()
    fig.savefig(path, dpi=160)
    plt.close(fig)


def generate_figures(panel: pd.DataFrame, results: dict[str, Any], out_dir: Path) -> dict[str, str]:
    out_dir.mkdir(parents=True, exist_ok=True)
    alpha = float(results["alpha"])
    periods = panel["period"]
    train_p, cal_p, test_p = temporal_split_mask(periods)
    tr = periods.isin(train_p).to_numpy()
    ca = periods.isin(cal_p).to_numpy()
    te = periods.isin(test_p).to_numpy()
    x = panel[FEATURE_COLS].to_numpy(dtype=float)
    y = panel[TARGET_COL].to_numpy(dtype=float)

    model = HistGradientBoostingRegressor(
        max_depth=6, learning_rate=0.08, max_iter=200, random_state=42
    )
    conf = ConformalRegressor(model=model, alpha=alpha)
    conf.fit(x[tr], y[tr], x[ca], y[ca])
    yhat, lo, hi = conf.predict_interval(x[te])

    paths = {
        "fig1_parity": "fig1_parity_temporal.png",
        "fig2_intervals": "fig2_conformal_intervals.png",
        "fig3_lofo": "fig3_lofo_mae.png",
        "fig4_alarms": "fig4_alarm_calibration.png",
    }
    _plot_parity(
        y[te],
        yhat,
        out_dir / paths["fig1_parity"],
        "Temporal held-out soft-sensor parity (UK NSTA PPRS)",
    )
    _plot_coverage(
        y[te],
        yhat,
        lo,
        hi,
        out_dir / paths["fig2_intervals"],
        "Conformal soft-sensor intervals on temporal test",
    )
    _plot_lofo_bars(results["lofo_external"]["per_field"], out_dir / paths["fig3_lofo"])
    _plot_alarm_calibration(results, out_dir / paths["fig4_alarms"])
    return paths


def run(
    *,
    data_dir: Path = DEFAULT_DATA,
    results_dir: Path = DEFAULT_RESULTS,
    force_download: bool = False,
    min_months: int = 36,
    alpha: float = 0.1,
    lofo_fields: int = 8,
) -> dict[str, Any]:
    data_dir = Path(data_dir)
    results_dir = Path(results_dir)
    results_dir.mkdir(parents=True, exist_ok=True)

    provenance = download_pprs(data_dir, force=force_download)
    raw, _ = load_cached(data_dir)
    panel = prepare_field_panel(raw)
    panel = select_active_fields(panel, min_months=min_months)

    metrics = evaluate_panel(panel, alpha=alpha, lofo_fields=lofo_fields)
    figure_paths = generate_figures(panel, metrics, results_dir / "figures")

    payload = {
        "product": "OGIM — Oil & Gas Field Intelligent Monitoring",
        "study": "Multi-field operational KPI soft-sensor with conformal false-alarm control",
        "maturity_level": 5,
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "dataset_provenance": provenance,
        "panel_summary": {
            "n_rows": int(len(panel)),
            "n_fields": int(panel["field"].nunique()),
            "period_min": int(panel["period"].min()),
            "period_max": int(panel["period"].max()),
            "min_months_per_field": min_months,
            "regions": sorted(panel["region"].dropna().unique().tolist()),
        },
        "metrics": metrics,
        "figures": figure_paths,
        "limits": [
            "Offline public monthly field aggregates — not live SCADA or NISOC plant deployment.",
            "Soft-sensor screening only; no closed-loop well control.",
            "UKCS geology/ops differ from Marun/NISOC; transfer requires local recalibration.",
            "Conformal coverage is approximate under field-level distribution shift.",
        ],
        "mutex_note": (
            "Dataset/claim distinct from DOF (Volve/NOD anomaly screening) and iLift "
            "(Petrobras 3W fault events)."
        ),
    }

    out_json = results_dir / "results.json"
    out_json.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    panel_path = results_dir / "panel_summary.csv"
    panel.groupby("field").agg(
        n_months=("period", "count"),
        oil_mean=("oil_mbd", "mean"),
        oil_std=("oil_mbd", "std"),
        region=("region", "first"),
    ).reset_index().to_csv(panel_path, index=False)
    return payload


if __name__ == "__main__":
    run()
