"""Download UK NSTA PPRS field production (public FeatureServer) with provenance."""

from __future__ import annotations

import hashlib
import json
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from urllib.parse import urlencode
from urllib.request import Request, urlopen

import pandas as pd

ITEM_ID = "dd38204275a04618ab7ddd00f87224e3"
ITEM_META_URL = f"https://www.arcgis.com/sharing/rest/content/items/{ITEM_ID}?f=json"
DATA_GOV_UK = (
    "https://www.data.gov.uk/dataset/e2c7af85-8b52-4ecc-ab8d-c4f0639d5459/"
    "ukcs-hydrocarbon-field-production-reports-pprs-points-wgs84"
)
LICENCE = "Open Government Licence v3.0 (UK) — https://www.nationalarchives.gov.uk/doc/open-government-licence/version/3/"
DEFAULT_PAGE = 1000


def _get_json(url: str, timeout: int = 120) -> dict[str, Any]:
    req = Request(url, headers={"User-Agent": "OGIM-NSTA-KPI-validation/1.0"})
    with urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


def resolve_feature_server() -> str:
    meta = _get_json(ITEM_META_URL)
    url = meta.get("url")
    if not url:
        raise RuntimeError("Could not resolve ArcGIS FeatureServer URL from item metadata")
    return url.rstrip("/")


def download_pprs(
    out_dir: Path,
    *,
    force: bool = False,
    page_size: int = DEFAULT_PAGE,
    max_records: int | None = None,
) -> dict[str, Any]:
    """
    Download all PPRS field-month rows into a parquet + CSV cache.

    Returns a provenance dictionary (source URL, licence, checksum, date, row count).
    """
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    parquet_path = out_dir / "ukcs_pprs_field_monthly.parquet"
    csv_path = out_dir / "ukcs_pprs_field_monthly.csv"
    prov_path = out_dir / "provenance.json"

    if parquet_path.exists() and prov_path.exists() and not force:
        return json.loads(prov_path.read_text(encoding="utf-8"))

    service = resolve_feature_server()
    layer = f"{service}/0"
    count_payload = _get_json(f"{layer}/query?where=1%3D1&returnCountOnly=true&f=json")
    total = int(count_payload["count"])
    if max_records is not None:
        total = min(total, max_records)

    rows: list[dict[str, Any]] = []
    offset = 0
    while offset < total:
        params = {
            "where": "1=1",
            "outFields": "*",
            "returnGeometry": "false",
            "resultOffset": offset,
            "resultRecordCount": min(page_size, total - offset),
            "orderByFields": "OBJECTID",
            "f": "json",
        }
        payload = _get_json(f"{layer}/query?{urlencode(params)}")
        feats = payload.get("features") or []
        if not feats:
            break
        for f in feats:
            rows.append(f["attributes"])
        offset += len(feats)
        # polite pacing for public endpoint
        time.sleep(0.05)
        if len(feats) < page_size:
            break

    df = pd.DataFrame(rows)
    if df.empty:
        raise RuntimeError("NSTA PPRS download returned zero rows")

    df.to_parquet(parquet_path, index=False)
    df.to_csv(csv_path, index=False)

    sha256 = hashlib.sha256(parquet_path.read_bytes()).hexdigest()
    downloaded_at = datetime.now(timezone.utc).isoformat()
    provenance = {
        "dataset": "UKCS hydrocarbon field production reports PPRS points (WGS84)",
        "publisher": "North Sea Transition Authority (NSTA)",
        "source_catalogue": DATA_GOV_UK,
        "arcgis_item_id": ITEM_ID,
        "feature_server": service,
        "licence": LICENCE,
        "downloaded_at_utc": downloaded_at,
        "n_rows": int(len(df)),
        "n_fields": int(df["FIELDNAME"].nunique()) if "FIELDNAME" in df.columns else None,
        "sha256_parquet": sha256,
        "files": {
            "parquet": str(parquet_path.name),
            "csv": str(csv_path.name),
        },
        "notes": (
            "Distinct from Petrobras 3W (iLift fault paper), Equinor Volve, and Norwegian "
            "SODIR/NOD production used by sibling OGIM/DOF/decline studies."
        ),
    }
    prov_path.write_text(json.dumps(provenance, indent=2), encoding="utf-8")
    return provenance


def load_cached(out_dir: Path) -> tuple[pd.DataFrame, dict[str, Any]]:
    out_dir = Path(out_dir)
    parquet_path = out_dir / "ukcs_pprs_field_monthly.parquet"
    prov_path = out_dir / "provenance.json"
    if not parquet_path.exists():
        raise FileNotFoundError(f"Missing cached data at {parquet_path}; run download first")
    df = pd.read_parquet(parquet_path)
    provenance = json.loads(prov_path.read_text(encoding="utf-8")) if prov_path.exists() else {}
    return df, provenance
