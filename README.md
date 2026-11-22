# StockPilot — observed-sales forecasting with hypothetical inventory scenarios

**State: M3 real-UCI holdout and local acceptance have been run by the owner; independent clean-room engineering verification and portfolio approval remain outstanding.** This project is local-first and is not connected to retailer inventory or purchasing systems.

## What this project demonstrates

A historical retailer can inspect weekly **observed merchandise sales** from UCI Online Retail II, compare simple one-week forecasting baselines with a single CatBoost candidate, review an untouched calendar holdout, and simulate two **hypothetical** replenishment rules using the *same* seeded demand proxy. It does **not** measure latent demand, verified on-hand inventory, supplier delays, true stockouts, causal cost savings, or production forecasting accuracy.

The architecture intentionally stays small: pure invoice/features/evaluation/simulation functions, one saved `ForecastService`, a FastAPI adapter and one Streamlit screen. No ERP, database, cloud service, scheduling framework or Docker is required.

## Quick start — independent clean checkout

Requirements: Python 3.11–3.13, `uv`, an internet connection for the official UCI dataset,
and enough space to process the original spreadsheet. **No API key or cloud service** is required.
The trained model, source workbook and processed dataset are intentionally not committed.
Run from the repository root:

```bash
uv sync --frozen
uv run pytest -q
uv run python scripts/prepare.py --download
uv run python scripts/train.py
uv run python scripts/evaluate.py --split holdout
uv run python scripts/simulate_example.py
uv run python scripts/case_study.py
```

The holdout evaluator loads the preselected development artifact and validates
source/model fingerprints before scoring. It never tunes or refits on the holdout.
On a **new independent checkout**, the command sequence above reproduces the fixed experiment.
On the owner's **existing, evaluated installation**, do not rerun selection or change
cohort/configuration to improve an already seen holdout result.

**Evaluation convention:** for each test target week `t+1`, observed sales through
week `t` are available as lag features. The 12 target weeks are twelve rolling
one-week-ahead predictions, **not** a 12-week fixed-origin forecast. The model,
cohort, selected method and prediction interval were frozen before the holdout.

Generated evidence includes `reports/backtest_holdout.csv`,
`reports/holdout_metrics.json`, and `docs/case_study.md`. The best holdout
baseline beat CatBoost; see the case study. This is an honest historical
benchmark, not a claim of improved live forecast accuracy.

### Verify live API and planner

Open terminal A:

```bash
cd ~/mohammad/stockpilot
uv run uvicorn stockpilot.api:app --host 127.0.0.1 --port 8766
```

Open terminal B:

```bash
cd ~/mohammad/stockpilot
uv run python scripts/smoke_http.py
```

All six real HTTP checks must pass, including rejection of unknown SKUs, negative stock and unsupported 4-week forecasts. Health/docs are `http://127.0.0.1:8766/health` and `http://127.0.0.1:8766/docs`; `/` is intentionally undefined (HTTP 404).

Open terminal C:

```bash
cd ~/mohammad/stockpilot
uv run streamlit run app.py
```

Inspect `http://localhost:8501`. The dashboard reads historical holdout coverage only when model, metadata and panel hashes match. Restart Streamlit after running the holdout evaluator to clear any cached service; historical coverage is not a future guarantee.

### Generate local engineering acceptance evidence

Once the real API smoke test succeeds and `docs/case_study.md` exists:

```bash
cd ~/mohammad/stockpilot
uv run python scripts/accept.py
cat reports/acceptance.md
```

This **reruns pytest** and validates the local raw workbook/source checksum, panel/model/holdout identities, six HTTP checks, case-study and lockfile presence. Result is `LOCAL_CHECKS_PASSED` or `BLOCKED`. It never declares `ENGINEERING_VERIFIED` or `PORTFOLIO_READY`, which require independent execution, scope/rights and human review.

For a clean independent Ubuntu run after publication, retain and commit `uv.lock`; then `uv sync --frozen` should be used. Obtain official UCI data with `uv run python scripts/prepare.py --download`, then run `train.py`, `evaluate.py --split holdout`, `simulate_example.py`, HTTP smoke and tests in order. GitHub CI runs fixture-only tests without the full UCI workbook; do not present CI as real-data evaluation evidence.

## Interpretation and limitations

`prepare.py` records the official source URL, DOI, CC BY 4.0 license, local
SHA-256, sheet cutover, returns/cancellations, duplicates and active-week policy.
`train.py` freezes 24 high-volume and six intermittent SKUs using the first 52
weeks, then compares three baselines with CatBoost at matching development origins.
It reserves the final 12 calendar weeks for one-step rolling evaluation.

The target is positive observed merchandise sales, not latent demand. The
activity flag is an *assumption*, not proof of inventory availability; stock,
lead time, costs and supplier behavior in the simulator are hypothetical.
Intermittent-SKU test coverage is particularly limited. The held-out result
was slightly worse than the moving-average baseline; there is no proven cost
or stockout reduction. The local demonstration bounds assumed opening stock to
1,000,000 units and each synthetic cost input to 1,000,000 currency-unspecified
units to avoid numerical overflow; values outside those bounds are rejected.

## What to send to an independent reviewer

After the local acceptance script passes, build a clean reviewer archive with:

```bash
uv run python scripts/make_review_zip.py --output ~/Downloads/StockPilot_Reviewer_Clean.zip
```

This includes `uv.lock`, source, tests, CI, docs and public-data-derived reports,
while excluding `.env`, private keys, source workbook, trained models and caches.
**Inspect the ZIP entries and source for private information before sharing.**
Do not use an unrestricted `zip -r` of the working directory.

Share the repository code (no raw UCI data or private material), `uv.lock`, `docs/case_study.md`, `reports/acceptance.md`, `reports/m3_pytest.txt`, `reports/holdout_metrics.json`, `reports/http_smoke.json`, and one authentic dashboard screenshot. The reviewer should reproduce the clean install, verify one transaction→SKU/week record, inspect selected model vs baselines, recalculate one simulator stock ledger, and inspect API error responses. Only then approve a GitHub release / Upwork case study.

**Attribution:** Chen, D. (2012). *Online Retail II* [Dataset]. UCI Machine Learning Repository. https://doi.org/10.24432/C5CG6D. Data license: CC BY 4.0; license is for the source dataset, not automatically for this repository's original code.

### Review history

M3 corrected the case-study generator to read actual nested simulation cost
fields from `reports/simulator_example.json`. After changing any generator or
scenario file, rerun `simulate_example.py`, `case_study.py`, and `accept.py`.
A development-manifest flag `full_holdout_has_not_been_scored` describes the
original development snapshot. Current holdout status lives in
`reports/holdout_metrics.json`; the frozen manifest must not be rewritten to
make the evaluation look different.
