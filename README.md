# OGIM — Marun Field Deployment (NISOC)

This repository is a **complete, independent copy (fork)** of the product [OGIM — Oil and Gas Field Smartification](https://github.com/parsasohrab1/OGIM---Oil-Gas-Intelligent-Monitoring), localized for a demonstration deployment on the **Marun field**, one of the fields of the **National Iranian South Oil Company (NISOC)**.

## Maturity level 5 evidence

**Status: maturity level 5** — validated prototype on **real public multi-field production data** with a one-command reproducible pipeline, held-out / leave-one-field-out evaluation, baselines, conformal uncertainty, figures, and `results.json` from a measured run.

### Claim (software study)

Multi-field **operational KPI soft-sensor screening** with **split-conformal false-alarm control** on UKCS monthly field production. This is offline decision-support analytics — **not** live SCADA integration, plant deployment, or closed-loop well control.

### Dataset (distinct from DOF / iLift siblings)

| Item | Value |
|---|---|
| Dataset | UKCS hydrocarbon field production reports (PPRS points, WGS84) |
| Publisher | North Sea Transition Authority (NSTA) |
| Catalogue | https://www.data.gov.uk/dataset/e2c7af85-8b52-4ecc-ab8d-c4f0639d5459/ukcs-hydrocarbon-field-production-reports-pprs-points-wgs84 |
| Licence | Open Government Licence v3.0 |
| Why this set | **Not** Petrobras 3W (iLift fault events), **not** Equinor Volve / Norwegian SODIR–NOD (DOF / decline siblings) |
| Panel used | 60,102 field–months · 258 oil fields · periods 1975–09 → 2026–09 |

Provenance (URL, licence, checksum, download timestamp) is recorded in `data/nsta_pprs/provenance.json` after download.

### How to reproduce (one command)

```bash
pip install -r validation/nsta_kpi/requirements.txt
python3 scripts/run_nsta_kpi_validation.py
# optional: python3 scripts/run_nsta_kpi_validation.py --force-download
python3 -m pytest tests/test_nsta_kpi.py -q
```

Outputs:

- `results/nsta_kpi/results.json` — metrics, splits, LOFO table, limits
- `results/nsta_kpi/figures/fig1_parity_temporal.png`
- `results/nsta_kpi/figures/fig2_conformal_intervals.png`
- `results/nsta_kpi/figures/fig3_lofo_mae.png`
- `results/nsta_kpi/figures/fig4_alarm_calibration.png`

### Headline measured results (from `results/nsta_kpi/results.json`)

Primary model: HistGradientBoosting soft-sensor + absolute-residual split conformal (α = 0.10).

| Protocol | Metric | Value |
|---|---|---|
| Temporal held-out test | MAE (mb/d) | **0.554** [95% CI 0.533–0.577] |
| Temporal held-out test | RMSE / R² | 1.546 / **0.971** |
| Temporal held-out test | Empirical coverage / alarm rate | **0.950** / 0.050 (nominal coverage 0.90) |
| Baseline — persistence lag-1 | MAE | 0.692 |
| Baseline — Ridge | MAE | 2.098 |
| Leave-one-field-out (8 largest fields) | Mean MAE / mean R² | 13.30 / 0.903 |
| Leave-one-field-out | Mean conformal coverage | 0.478 (honest under field shift) |

### Limits (honest)

- Public **monthly field aggregates**, not high-frequency well sensors or NISOC Marun SCADA.
- Soft-sensor **screening** only; no closed-loop control and no claim of plant deployment.
- UKCS operations/geology differ from Marun; local recalibration is required before any operational use.
- Conformal coverage degrades under leave-one-field-out shift — reported explicitly above.

### Earlier Petrobras 3W anomaly experiment (superseded for this paper)

A prior anomaly-detector evaluation on Petrobras 3W found a **degenerate always-alarm** detector (macro-F1 ≈ 0.45; false alarms every minute) under a fixed leakage-audited protocol. That experiment remains in `docs/validation-real-data.md` / `results/3w_validation_results.json` for provenance, but **maturity level 5 for this product is evidenced by the NSTA KPI soft-sensor study above**, not by the failed 3W anomaly detector.

---

## Demo / synthetic Marun data (architecture)

Dashboard demo values remain **synthetic/demonstration data**, not confidential Marun field data. Architecture, services, and data model are real; connecting NISOC SCADA/Historian is out of scope for this validation paper.

## Why a separate repo, independent of the Dehloran field?

- **Fully independent storage**: This fork has its own infrastructure (PostgreSQL, TimescaleDB, Kafka, Redis) and code; it shares no data or database with the Dehloran field sample.
- **Complete localization**: All 9 local data modules (`marunField`, `marunAlerts`, `marunScada`, `marunDvr`, `marunRul`, `marunAr`, `marunMl`, `marunLstm`, `marunFederated`) and all front-end pages were rewritten for the Marun field: 24 wells with IDs `MRN-01`…`MRN-24`, NISOC as the client, a sour light-to-medium crude with an API gravity of ≈34.5, and the Asmari–Bangestan reservoir (demonstration depths of 2800 to 4300 m).

## Architecture and technology

The same microservice architecture as the main product, unchanged:

| Layer | Technology |
|---|---|
| Front end | React 18, TypeScript, Vite, Recharts |
| Back end | FastAPI, Python 3.10+, SQLAlchemy |
| Data stream processing | Apache Kafka |
| Database | PostgreSQL, TimescaleDB, Redis |
| Monitoring | Prometheus, Grafana, OpenTelemetry, Tempo |
| 15 back-end microservices | API Gateway, Auth, Data Ingestion, ML Inference, Alert, Reporting, Command & Control, Tag Catalog, Digital Twin, Edge Computing, ERP Integration, DVR, Remote Operations, Data Variables, Storage Optimization |

See `docker-compose.dev.yml` for the full details of each service and its ports.

## Offline/demo run (without a back end)

```bash
cd frontend/web
npm install
npm run dev:offline
```
Then open `http://localhost:3000`. The dashboard works fully offline with Marun field demo data — exactly matching the "try the real API → local fallback" behavior implemented in the main product.

## Full run with the back end

```bash
docker compose -f docker-compose.dev.yml up
```
All services (back end, Kafka, PostgreSQL/TimescaleDB, Redis, Prometheus/Grafana) come up from this repo alone, completely independent of any other deployment.

## Mapping to the product backlog

This fork implements one of the main product's backlog items ("multi-field support") in a practical, independent way; to connect real data from the Marun field or other NISOC fields in the future, see the data-source notes above.
