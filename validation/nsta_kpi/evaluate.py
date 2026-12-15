"""Metrics, baselines, and leave-one-field-out evaluation helpers."""

from __future__ import annotations

from typing import Any

import numpy as np
import pandas as pd
from sklearn.ensemble import HistGradientBoostingRegressor
from sklearn.linear_model import Ridge
from sklearn.metrics import mean_absolute_error, mean_squared_error, r2_score
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import StandardScaler

from .conformal import ConformalRegressor
from .features import FEATURE_COLS, TARGET_COL


def _rmse(y_true, y_pred) -> float:
    return float(np.sqrt(mean_squared_error(y_true, y_pred)))


def point_metrics(y_true, y_pred) -> dict[str, float]:
    y_true = np.asarray(y_true, dtype=float)
    y_pred = np.asarray(y_pred, dtype=float)
    return {
        "mae": float(mean_absolute_error(y_true, y_pred)),
        "rmse": _rmse(y_true, y_pred),
        "r2": float(r2_score(y_true, y_pred)),
        "n": int(len(y_true)),
    }


def bootstrap_metric_ci(
    y_true,
    y_pred,
    *,
    metric: str = "mae",
    n_boot: int = 500,
    seed: int = 42,
) -> dict[str, float]:
    rng = np.random.default_rng(seed)
    y_true = np.asarray(y_true, dtype=float)
    y_pred = np.asarray(y_pred, dtype=float)
    n = len(y_true)
    vals = []
    for _ in range(n_boot):
        idx = rng.integers(0, n, size=n)
        m = point_metrics(y_true[idx], y_pred[idx])
        vals.append(m[metric])
    arr = np.asarray(vals, dtype=float)
    return {
        "mean": float(np.mean(arr)),
        "ci95_low": float(np.quantile(arr, 0.025)),
        "ci95_high": float(np.quantile(arr, 0.975)),
    }


def coverage_and_alarms(y_true, lo, hi, alpha: float) -> dict[str, float]:
    y_true = np.asarray(y_true, dtype=float)
    lo = np.asarray(lo, dtype=float)
    hi = np.asarray(hi, dtype=float)
    inside = (y_true >= lo) & (y_true <= hi)
    coverage = float(np.mean(inside))
    alarm_rate = float(1.0 - coverage)
    return {
        "empirical_coverage": coverage,
        "nominal_coverage": float(1.0 - alpha),
        "alarm_rate": alarm_rate,
        "coverage_gap": float(coverage - (1.0 - alpha)),
        "n_alarms": int(np.sum(~inside)),
        "n": int(len(y_true)),
    }


def make_models(random_state: int = 42) -> dict[str, Any]:
    return {
        "persistence_lag1": "persistence",
        "ridge": Pipeline(
            [
                ("scaler", StandardScaler()),
                ("model", Ridge(alpha=1.0)),
            ]
        ),
        "hgb": HistGradientBoostingRegressor(
            max_depth=6,
            learning_rate=0.08,
            max_iter=200,
            random_state=random_state,
        ),
    }


def temporal_split_mask(periods: pd.Series, train_frac: float = 0.6, cal_frac: float = 0.2):
    """Chronological split on unique periods (shared calendar for multi-field)."""
    uniq = np.array(sorted(periods.unique()))
    n = len(uniq)
    n_train = max(1, int(n * train_frac))
    n_cal = max(1, int(n * cal_frac))
    train_p = set(uniq[:n_train])
    cal_p = set(uniq[n_train : n_train + n_cal])
    test_p = set(uniq[n_train + n_cal :])
    if not test_p:
        # ensure non-empty test: peel last cal periods
        cal_list = sorted(cal_p)
        move = max(1, len(cal_list) // 3)
        test_p = set(cal_list[-move:])
        cal_p = set(cal_list[:-move]) or set(cal_list[:1])
    return train_p, cal_p, test_p


def evaluate_panel(
    panel: pd.DataFrame,
    *,
    alpha: float = 0.1,
    random_state: int = 42,
    lofo_fields: int = 8,
) -> dict[str, Any]:
    """
    Primary protocol:
      1) Temporal train/cal/test on shared calendar (in-distribution KPI soft-sensor).
      2) Leave-one-field-out on held-out fields (external multi-field generalization).
    """
    models = make_models(random_state=random_state)
    x_all = panel[FEATURE_COLS].to_numpy(dtype=float)
    y_all = panel[TARGET_COL].to_numpy(dtype=float)
    periods = panel["period"]
    train_p, cal_p, test_p = temporal_split_mask(periods)

    tr = periods.isin(train_p).to_numpy()
    ca = periods.isin(cal_p).to_numpy()
    te = periods.isin(test_p).to_numpy()

    results: dict[str, Any] = {
        "alpha": alpha,
        "feature_columns": FEATURE_COLS,
        "target": TARGET_COL,
        "split": {
            "n_train": int(tr.sum()),
            "n_cal": int(ca.sum()),
            "n_test": int(te.sum()),
            "n_fields_total": int(panel["field"].nunique()),
            "train_periods": sorted(int(p) for p in train_p),
            "cal_periods": sorted(int(p) for p in cal_p)[:5] + ["..."],
            "test_period_start": int(min(test_p)) if test_p else None,
            "test_period_end": int(max(test_p)) if test_p else None,
        },
        "temporal_test": {},
        "lofo_external": {},
    }

    # --- Temporal held-out ---
    for name, model in models.items():
        if name == "persistence_lag1":
            y_pred = panel.loc[te, "oil_lag1"].to_numpy(dtype=float)
            metrics = point_metrics(y_all[te], y_pred)
            # Naive residual quantiles on cal for alarm baseline
            cal_resid = np.abs(
                panel.loc[ca, TARGET_COL].to_numpy(dtype=float)
                - panel.loc[ca, "oil_lag1"].to_numpy(dtype=float)
            )
            q = float(np.quantile(cal_resid, 1 - alpha, method="higher"))
            lo, hi = y_pred - q, y_pred + q
            conf = coverage_and_alarms(y_all[te], lo, hi, alpha)
            results["temporal_test"][name] = {
                "point": metrics,
                "mae_bootstrap": bootstrap_metric_ci(y_all[te], y_pred, metric="mae"),
                "conformal_like": conf,
                "qhat": q,
            }
            continue

        conf_model = ConformalRegressor(model=model, alpha=alpha)
        conf_model.fit(x_all[tr], y_all[tr], x_all[ca], y_all[ca])
        yhat, lo, hi = conf_model.predict_interval(x_all[te])
        metrics = point_metrics(y_all[te], yhat)
        conf = coverage_and_alarms(y_all[te], lo, hi, alpha)
        results["temporal_test"][name] = {
            "point": metrics,
            "mae_bootstrap": bootstrap_metric_ci(y_all[te], yhat, metric="mae"),
            "r2_bootstrap": bootstrap_metric_ci(y_all[te], yhat, metric="r2"),
            "conformal": conf,
            "qhat": conf_model.qhat_,
        }

    # Primary OGIM model = HGB + conformal
    primary = results["temporal_test"]["hgb"]

    # --- Leave-one-field-out external ---
    field_counts = panel.groupby("field").size().sort_values(ascending=False)
    holdout_fields = list(field_counts.index[:lofo_fields])
    lofo_rows = []
    for field in holdout_fields:
        train_df = panel[panel["field"] != field]
        test_df = panel[panel["field"] == field]
        # chronological cal within train fields
        tr_p, ca_p, _ = temporal_split_mask(train_df["period"], train_frac=0.7, cal_frac=0.3)
        tr_m = train_df["period"].isin(tr_p).to_numpy()
        ca_m = train_df["period"].isin(ca_p).to_numpy()
        if tr_m.sum() < 50 or ca_m.sum() < 20 or len(test_df) < 12:
            continue
        model = HistGradientBoostingRegressor(
            max_depth=6, learning_rate=0.08, max_iter=200, random_state=random_state
        )
        conf_model = ConformalRegressor(model=model, alpha=alpha)
        x_tr = train_df.loc[tr_m, FEATURE_COLS].to_numpy(dtype=float)
        y_tr = train_df.loc[tr_m, TARGET_COL].to_numpy(dtype=float)
        x_ca = train_df.loc[ca_m, FEATURE_COLS].to_numpy(dtype=float)
        y_ca = train_df.loc[ca_m, TARGET_COL].to_numpy(dtype=float)
        conf_model.fit(x_tr, y_tr, x_ca, y_ca)
        x_te = test_df[FEATURE_COLS].to_numpy(dtype=float)
        y_te = test_df[TARGET_COL].to_numpy(dtype=float)
        yhat, lo, hi = conf_model.predict_interval(x_te)
        row = {
            "field": field,
            "n_test": int(len(test_df)),
            **{f"point_{k}": v for k, v in point_metrics(y_te, yhat).items()},
            **coverage_and_alarms(y_te, lo, hi, alpha),
            "qhat": conf_model.qhat_,
        }
        # persistence baseline on same field
        y_pers = test_df["oil_lag1"].to_numpy(dtype=float)
        row["persistence_mae"] = float(mean_absolute_error(y_te, y_pers))
        row["persistence_r2"] = float(r2_score(y_te, y_pers))
        lofo_rows.append(row)

    lofo_df = pd.DataFrame(lofo_rows)
    results["lofo_external"] = {
        "fields": holdout_fields,
        "per_field": lofo_rows,
        "summary": {
            "mae_mean": float(lofo_df["point_mae"].mean()) if len(lofo_df) else None,
            "mae_std": float(lofo_df["point_mae"].std(ddof=1)) if len(lofo_df) > 1 else None,
            "r2_mean": float(lofo_df["point_r2"].mean()) if len(lofo_df) else None,
            "coverage_mean": float(lofo_df["empirical_coverage"].mean())
            if len(lofo_df)
            else None,
            "alarm_rate_mean": float(lofo_df["alarm_rate"].mean()) if len(lofo_df) else None,
            "persistence_mae_mean": float(lofo_df["persistence_mae"].mean())
            if len(lofo_df)
            else None,
        },
    }

    results["headline"] = {
        "primary_model": "hist_gradient_boosting + split_conformal",
        "temporal_test_mae": primary["point"]["mae"],
        "temporal_test_rmse": primary["point"]["rmse"],
        "temporal_test_r2": primary["point"]["r2"],
        "temporal_test_mae_ci95": [
            primary["mae_bootstrap"]["ci95_low"],
            primary["mae_bootstrap"]["ci95_high"],
        ],
        "temporal_coverage": primary["conformal"]["empirical_coverage"],
        "temporal_alarm_rate": primary["conformal"]["alarm_rate"],
        "nominal_coverage": 1.0 - alpha,
        "lofo_mae_mean": results["lofo_external"]["summary"]["mae_mean"],
        "lofo_r2_mean": results["lofo_external"]["summary"]["r2_mean"],
        "lofo_coverage_mean": results["lofo_external"]["summary"]["coverage_mean"],
        "vs_persistence_temporal_mae": results["temporal_test"]["persistence_lag1"]["point"][
            "mae"
        ],
        "vs_ridge_temporal_mae": results["temporal_test"]["ridge"]["point"]["mae"],
    }
    return results
