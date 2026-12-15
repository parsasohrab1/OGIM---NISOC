"""Feature engineering for multi-field operational KPI soft-sensing."""

from __future__ import annotations

import numpy as np
import pandas as pd

FEATURE_COLS = [
    "oil_lag1",
    "oil_lag2",
    "oil_lag3",
    "oil_roll3",
    "agas_mbd",
    "water_mbd",
    "inj_water_mbd",
    "gas_flare_vol",
    "gas_pipe_vol",
    "oil_density",
    "gor_proxy",
    "water_cut_proxy",
    "month_sin",
    "month_cos",
]

TARGET_COL = "oil_mbd"


def prepare_field_panel(raw: pd.DataFrame) -> pd.DataFrame:
    """
    Build a tidy monthly panel for oil-producing reporting units.

    Soft-sensor target: oil production rate (mb/d).
    Inputs: lagged oil KPI, gas/water/injection/flare auxiliaries (operational soft-sensor).
    """
    df = raw.copy()
    # Keep oil field unit types with measurable oil
    oil_types = {
        "Oil Field Exporting to Pipeline",
        "Oil Tanker to Loader",
        "Onshore Oil Field",
    }
    if "UNITTYPDES" in df.columns:
        df = df[df["UNITTYPDES"].isin(oil_types)].copy()

    rename = {
        "FIELDNAME": "field",
        "PERIODYR": "year",
        "PERIODMNTH": "month",
        "OILPRODMBD": "oil_mbd",
        "AGASPROMMS": "agas_mbd",
        "WATPRODMBD": "water_mbd",
        "INJWATMBD": "inj_water_mbd",
        "GASFLARVOL": "gas_flare_vol",
        "GASPIPVOL": "gas_pipe_vol",
        "OILPRDDENS": "oil_density",
        "FIELDAREA": "region",
        "LOCATION": "location",
    }
    missing = [c for c in rename if c not in df.columns]
    if missing:
        raise KeyError(f"Unexpected NSTA schema; missing columns: {missing}")

    panel = df[list(rename)].rename(columns=rename)
    for c in [
        "oil_mbd",
        "agas_mbd",
        "water_mbd",
        "inj_water_mbd",
        "gas_flare_vol",
        "gas_pipe_vol",
        "oil_density",
    ]:
        panel[c] = pd.to_numeric(panel[c], errors="coerce")

    panel["year"] = pd.to_numeric(panel["year"], errors="coerce").astype("Int64")
    panel["month"] = pd.to_numeric(panel["month"], errors="coerce").astype("Int64")
    panel = panel.dropna(subset=["field", "year", "month", "oil_mbd"])
    panel = panel[panel["oil_mbd"] > 0].copy()

    # Aggregate rare duplicate field-month rows (reporting-unit overlaps)
    agg_cols = [
        "oil_mbd",
        "agas_mbd",
        "water_mbd",
        "inj_water_mbd",
        "gas_flare_vol",
        "gas_pipe_vol",
        "oil_density",
    ]
    panel = (
        panel.groupby(["field", "year", "month"], as_index=False)
        .agg(
            {
                **{c: "sum" for c in agg_cols if c != "oil_density"},
                "oil_density": "mean",
                "region": "first",
                "location": "first",
            }
        )
        .sort_values(["field", "year", "month"])
    )

    panel["period"] = panel["year"].astype(int) * 100 + panel["month"].astype(int)
    panel["month_sin"] = np.sin(2 * np.pi * panel["month"].astype(float) / 12.0)
    panel["month_cos"] = np.cos(2 * np.pi * panel["month"].astype(float) / 12.0)

    # Per-field lags / rolling KPI features
    g = panel.groupby("field", group_keys=False)
    panel["oil_lag1"] = g["oil_mbd"].shift(1)
    panel["oil_lag2"] = g["oil_mbd"].shift(2)
    panel["oil_lag3"] = g["oil_mbd"].shift(3)
    panel["oil_roll3"] = g["oil_mbd"].transform(
        lambda s: s.shift(1).rolling(3, min_periods=1).mean()
    )

    # Proxies commonly monitored as operational KPIs
    panel["gor_proxy"] = panel["agas_mbd"] / panel["oil_mbd"].clip(lower=1e-6)
    panel["water_cut_proxy"] = panel["water_mbd"] / (
        panel["oil_mbd"] + panel["water_mbd"]
    ).clip(lower=1e-6)

    panel = panel.dropna(subset=FEATURE_COLS + [TARGET_COL]).reset_index(drop=True)
    return panel


def select_active_fields(panel: pd.DataFrame, min_months: int = 36) -> pd.DataFrame:
    counts = panel.groupby("field").size()
    keep = counts[counts >= min_months].index
    return panel[panel["field"].isin(keep)].copy()
