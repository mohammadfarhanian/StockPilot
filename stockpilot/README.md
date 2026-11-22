# StockPilot — observed-sales forecasting and hypothetical inventory planner

**State: M2 code implemented and tested on synthetic fixtures; a real UCI M2 run, UI inspection, independent holdout assessment, owner approval and GitHub release are still pending.** This is a local-first portfolio project, not a live purchasing or inventory control product.

## Update an existing StockPilot M1 directory on Ubuntu

Keep `~/mohammad/stockpilot/data/raw/online_retail_II.xlsx`, `data/processed/`, `artifacts/`, `reports/`, your local `uv.lock` and any Git work. This update ZIP contains no source workbook, trained model or private data; it overwrites only source/docs/tests and adds new scripts.

```bash
cd ~/mohammad
unzip -o ~/Downloads/StockPilot_M2_Update.zip
cd stockpilot
uv sync
uv run pytest -q
uv run python scripts/train.py
uv run python scripts/simulate_example.py
```

`uv sync` updates the existing local lockfile to the new FastAPI, Streamlit and uvicorn dependencies. Preserve and eventually commit `uv.lock` with the repository. Preparation need not be repeated unless you change its source data; use `uv run python scripts/prepare.py` if the processed panel is missing, or `--download` on a fresh installation.

M2 `train.py` additionally writes `reports/evaluation_population_audit.json`: this is crucial because the original real-UCI M1 development results had only **17 intermittent-SKU prediction rows, all with zero observed target sales**. That was **not** evidence of successful intermittent product forecasting.

## Real HTTP server and smoke check

Open one terminal:

```bash
cd ~/mohammad/stockpilot
uv run uvicorn stockpilot.api:app --host 127.0.0.1 --port 8766
```

In a **second terminal**, run a genuine localhost smoke sequence:

```bash
cd ~/mohammad/stockpilot
uv run python scripts/smoke_http.py
cat reports/http_smoke.json
```

The smoke checks `GET /health`, real forecast and simulation requests, then three rejected requests: unknown SKU (404), negative opening stock (422), and unsupported 4-week horizon (422). All six checks must pass. The `scripts/smoke_http.py` command derives the current eligible SKU and frozen as-of week from saved metadata; do **not** hardcode fictitious dates. If server data is missing, `/health` returns 503, not a false healthy result.

## One-page planner

Open a **third terminal**:

```bash
cd ~/mohammad/stockpilot
uv run streamlit run app.py
```

Open the URL displayed by Streamlit (normally `http://localhost:8501`). Choose one of the 30 frozen cohort SKUs. The page shows observed-sales history including zero weeks, aligned development backtests, one-week forecasts where legitimately eligible, and two paired hypothetical reorder-policy simulations. If the SKU is inactive or has insufficient as-of history, the app displays its historical evidence but blocks forecasts and scenarios.

Inventory controls include synthetic opening stock, supplier lead time in integer weeks, holding cost, shortage penalty, fixed order fee, demand-resampling seed and simulation duration. The simulated order-up-to rule is `ceil(predicted weekly units * (lead time + 1))`. Both policies get *the same* seeded resampled historical-sales demand proxy. Their cost difference **must not** be represented as observed savings or evidence of real stockout reduction.

### Service contract

- `POST /forecast`: `{ "sku_id": "21212", "as_of_week": "2011-09-05", "horizon_weeks": 1 }` (illustrative values from the user's M1 evidence; use actual metadata).
- `POST /inventory-scenario`: the above plus `opening_stock`, `lead_time_weeks`, `weeks`, `holding_cost_per_unit_week`, `shortage_cost_per_unit`, `fixed_order_cost`, `seed`.
- `GET /health`: verifies artifact loading/readiness.

**Only the saved pre-holdout as-of date is supported.** This is an evidence-driven historical demonstration, not a rolling production forecaster. The latest 12 weeks of the UCI source have not been opened for final holdout scoring. The exported forecast intervals are dev-calibrated and their approximately 90% development coverage is optimistic, not validated future coverage.

## Evidence for M2 review

```bash
cd ~/mohammad/stockpilot
zip -j ~/Downloads/StockPilot_M2_Evidence.zip \
  reports/evaluation_population_audit.json \
  reports/forecast_metrics_dev.json \
  reports/interval_checks.json \
  reports/http_smoke.json \
  reports/simulator_example.json \
  reports/split_manifest.json
```

Upload `StockPilot_M2_Evidence.zip`, the `uv run pytest -q` output, and optionally one authentic Streamlit screenshot for review. **Do not package or upload the original UCI workbook or the trained model unless requested.** The screenshot and human usability check are still outstanding at the ZIP creation point.

## Methodological/portfolio limits

- Source: Daqing Chen (2012), UCI Online Retail II, DOI [10.24432/C5CG6D](https://doi.org/10.24432/C5CG6D), CC BY 4.0. License and local checksum are recorded in `reports/source_ledger.json` after preparation. Credit the dataset on GitHub.
- Observed **positive paid merchandise sales** are not latent customer demand. Returns/cancellations are separate audit data. SKU activity and zero-sales weeks are proxies, not verified inventory availability.
- M0 reconciled 4,704 classified sale SKUs against 4,672 weekly-panel SKUs; 32 appear only in deliberately excluded partial weeks. Gross units reconcile. 22,523 old-sheet overlap rows were excluded and 11,814 exact invoice-line duplicates retained according to the declared policy; source semantics still warrant independent review.
- M1 real development baseline MAE (4-week average) 236.22 vs selected CatBoost 199.34 across 273 aligned forecast pairs; WAPE 59.2%. The improvement is **15.6% on development only**, not guaranteed future improvement. High-volume SKUs dominate; intermittent performance was worse.
- Next step M3: frozen holdout (MAE, WAPE, bias, interval coverage), verify real API and UI logs, fix any important failures, independent Ubuntu reproduction, short case study and owner release approval. GitHub publication is delayed until then.

See `docs/decisions.md`, `docs/m2_review.md` and `docs/plan_v3.md`.
