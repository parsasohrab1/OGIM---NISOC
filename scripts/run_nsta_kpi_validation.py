#!/usr/bin/env python3
"""One-command maturity level 5 validation for OGIM KPI soft-sensing on UK NSTA PPRS.

Usage (from repo root):
  python scripts/run_nsta_kpi_validation.py
  python scripts/run_nsta_kpi_validation.py --force-download
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from validation.nsta_kpi.pipeline import run  # noqa: E402


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--force-download", action="store_true")
    p.add_argument("--min-months", type=int, default=36)
    p.add_argument("--alpha", type=float, default=0.1)
    p.add_argument("--lofo-fields", type=int, default=8)
    args = p.parse_args()

    payload = run(
        force_download=args.force_download,
        min_months=args.min_months,
        alpha=args.alpha,
        lofo_fields=args.lofo_fields,
    )
    h = payload["metrics"]["headline"]
    print("=== OGIM maturity level 5 — NSTA KPI soft-sensor ===")
    print(json.dumps(h, indent=2))
    print(f"Wrote {ROOT / 'results' / 'nsta_kpi' / 'results.json'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
