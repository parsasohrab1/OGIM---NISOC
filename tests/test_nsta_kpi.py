"""Unit tests for OGIM NSTA KPI soft-sensor validation (no network required)."""

from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from validation.nsta_kpi.conformal import ConformalRegressor
from validation.nsta_kpi.evaluate import coverage_and_alarms, point_metrics
from validation.nsta_kpi.features import FEATURE_COLS, TARGET_COL, prepare_field_panel
from sklearn.linear_model import Ridge


def _synthetic_raw(n_fields: int = 4, n_months: int = 48) -> pd.DataFrame:
    rows = []
    oid = 1
    for fi in range(n_fields):
        field = f"FIELD_{fi}"
        oil = 10.0 + fi
        for t in range(n_months):
            year = 2018 + t // 12
            month = t % 12 + 1
            oil = max(0.5, oil + np.random.default_rng(fi * 100 + t).normal(0, 0.4))
            water = 2.0 + 0.1 * t
            gas = 0.5 * oil
            rows.append(
                {
                    "OBJECTID": oid,
                    "FIELDNAME": field,
                    "FIELDAREA": "CNS",
                    "LOCATION": "Offshore",
                    "UNITTYPDES": "Oil Field Exporting to Pipeline",
                    "PERIODYR": year,
                    "PERIODMNTH": month,
                    "OILPRODMBD": oil,
                    "AGASPROMMS": gas,
                    "WATPRODMBD": water,
                    "INJWATMBD": 1.0,
                    "GASFLARVOL": 0.1,
                    "GASPIPVOL": gas * 800,
                    "OILPRDDENS": 780.0,
                }
            )
            oid += 1
    return pd.DataFrame(rows)


def test_prepare_field_panel_builds_features():
    panel = prepare_field_panel(_synthetic_raw())
    assert len(panel) > 0
    for c in FEATURE_COLS + [TARGET_COL, "field", "period"]:
        assert c in panel.columns
    assert (panel[TARGET_COL] > 0).all()


def test_conformal_coverage_reasonable():
    rng = np.random.default_rng(0)
    x = rng.normal(size=(200, 3))
    y = x @ np.array([1.5, -0.7, 0.2]) + rng.normal(scale=0.3, size=200)
    conf = ConformalRegressor(model=Ridge(alpha=0.1), alpha=0.1)
    conf.fit(x[:100], y[:100], x[100:150], y[100:150])
    yhat, lo, hi = conf.predict_interval(x[150:])
    cov = coverage_and_alarms(y[150:], lo, hi, 0.1)
    assert 0.7 <= cov["empirical_coverage"] <= 1.0
    assert conf.qhat_ is not None and conf.qhat_ > 0
    m = point_metrics(y[150:], yhat)
    assert m["mae"] < 1.0


def test_pipeline_imports():
    from validation.nsta_kpi import pipeline  # noqa: F401
