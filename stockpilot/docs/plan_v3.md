# StockPilot — revised 7-day implementation plan

**Project:** #04 — Demand Forecasting and Inventory Decision Platform  
**Revision:** v3, 2026-11-21 — ModelRescue maturity handoff incorporated; scope and real-evidence gates added.
**Status:** PLAN / NOT_STARTED. No new tests, empirical metrics, CI, videos, or owner approvals are claimed in this V3 update.
**Time:** 7 focused days, typically ~7–9 hours/day **for this project alone**; team's estimate 55–85 builder-hours.  
**Source:** `04_STOCKPILOT_PROJECT_SPEC.md` in team's ZIP; this focused plan preserves the essential evaluation and simulation requirements.

**Quality reference:** `UPWORK_PROJECT_MATURITY_AND_SPEC_UPGRADE_HANDOFF(1).md` (ModelRescue 2026-11-21); project identity and technical content remain grounded in the original team spec and V2.

**Important:** V3 tightens the specification, not the implementation. Proposals, test commands and evidence paths below must be created and executed in the project chat.

## 1. User problem and finished demonstration

**Buyer:** Small retailer planning weekly replenishment from historical transactions.

**Deliverable:** Prepare public transaction data into a SKU/week sales history; compare naive forecasts against one boosting model using rolling-origin validation; expose understandable future observed-sales estimates and a **hypothetical** inventory-policy comparison in a simple API and Streamlit dashboard.

**2-minute demonstration:** choose SKU -> show sales history and zero weeks -> baseline vs model backtest -> forecast with measured interval coverage -> change simulated lead time/stock -> show two simulated policies under same demand assumptions -> show one invalid scenario rejected.

### What we must NOT pretend

- Public [UCI Online Retail II](https://archive.ics.uci.edu/dataset/502/online+retail+ii) provides **transaction sales**, not true latent demand, verified on-hand inventory, stockouts or real lead times.
- Output forecasts are for **observed sales**, not demonstrated unconstrained demand; inventory opening stock, cost and supplier lead time are made-up **scenario parameters** clearly labeled on UI/export.
- Never report proven reduction in stockouts, lost sales or inventory costs. Say *simulation result under assumptions*, never real financial impact.
- Returns and cancellations must be reconciled with an explicit target policy; negatives should not quietly become negative demand.
- Results on high-volume SKUs cannot be claimed to generalize to sparse/cold-start SKUs.

## 1A. MMD contract, full-scope differences and approval

**Buyer-facing promise (MMD):** Turn public retail invoices into auditable SKU/week *observed-sales* forecasts and use those forecasts to compare two **hypothetical** replenishment rules under the same simulated assumptions. There are no real on-hand inventories, supplier lead times or measured stockout reductions in the source.

**Three non-negotiable visible workflows:**
1. **Audit and forecast:** Show returns/cancellations handling, active-week zero logic, a weak/intermittent SKU, rolling-origin comparisons against legitimate baselines, error and interval coverage.
2. **Simulate transparently:** A user changes assumed opening stock, lead time and simple cost inputs; the same seeded demand proxy runs through a baseline versus forecast-informed replenishment policy; show stock trajectory, stockouts *in simulation* and cost assumptions.
3. **Serve and reject:** API and one Streamlit page use the same saved forecast logic; impossible input (negative stock, unknown SKU or invalid horizon) returns a real error.

| Original blueprint / V2 feature | MMD decision for V3 | Deferred or qualification | Approval needed? |
|---|---|---|---|
| Invoice → weekly panel and returns | **Required** | Unknown stockout-censoring and launch/discontinuation assumptions explicitly disclosed | No |
| Seasonal naive and boosting | **Required**: naive/moving average/seasonal-when-valid vs one CatBoost candidate | Multiple model families and tuning search deferred | No |
| Rolling-origin comparisons by horizon | **Required** for the chosen forecast horizon | Start with **1-week-ahead**; a 4-week horizon is a possible extension | **Yes if team expects multiple horizons in initial demo** |
| Intervals with measured coverage | **Required** | Do not imply distribution-free guarantees or actual demand-interval coverage | No |
| Inventory policies & scenario UI | **Required**: deterministic paired policies and explicit simulation disclaimer | Supplier integration/actual cost and stockout impact unavailable | No |
| Bulk exports, ERP, database, background workers | **Deferred** | No direct business need in one-week demonstration | No |

**Owner decision ledger:** any material reduction of original-MMD horizon or UI claims needs recorded owner/date/reason; ``DEFERRED_APPROVED`` only after approval. Stop development at agreed verified MMD; batch video/publication later.

## 2. Minimal architecture and sensible OOP

```text
UCI invoices -> quality/returns audit -> SKU-week observed sales panel
                                              |
                            time-cutoff lags + rolling-origin backtest
                                              |
                             baseline forecasts vs one CatBoost regressor
                                              |
                       residual intervals + simple reorder-policy simulator
                                              |
                              FastAPI + one Streamlit planner page
```

```text
stockpilot/
  README.md  pyproject.toml  uv.lock  AGENTS.md
  src/stockpilot/
    data.py           # load invoices, reconcile returns, build SKU-week panel
    features.py       # as-of lag/rolling features; pure functions
    forecasting.py    # baseline/boosting/backtest, interval estimate
    inventory.py      # pure deterministic simulation and policies
    service.py        # ONE ForecastService loads artifacts and predicts
    api.py            # Pydantic forecast/scenario requests, /health
  app.py              # Streamlit SKU view / scenario controls
  scripts/prepare.py  scripts/train.py  scripts/evaluate.py
  tests/test_data.py  tests/test_leakage.py  tests/test_inventory.py  tests/test_api.py
  reports/            # actual metrics, figures and audit counts
  docs/decisions.md  docs/case_study.md
```

**OO only for loaded state:** `ForecastService(model, feature_config, metadata)` with `.forecast()`. Pure functions for invoice aggregation, lag creation, metrics and inventory arithmetic. This is already modular enough. A dictionary of simple baseline functions is sufficient; no Strategy subclasses, abstract repository interfaces, orchestration engine, model-serving microservice or supplier API. The Streamlit page must reuse the same model/service and not independently calculate forecasts.

**API minimal vertical slice:** `POST /forecast` (`sku_id`, `as_of_week`, `horizon_weeks`), `POST /inventory-scenario` (declared hypothetical stock, lead time, costs, order policy), `GET /health`. Save backtest results as JSON/CSV, not an endpoint unless a real use case demands it.

**Dependencies:** Python, pandas/Polars (pick **one** data-frame library initially), NumPy, scikit-learn, CatBoost, FastAPI/Pydantic, Streamlit/Plotly, pytest, lockfile; Docker optional if genuinely useful and verified. No Airflow, Redis, timeseries DB, ERP connectors, forecasting framework zoo or cloud resources.

## 3. Definitions that determine whether the ML is trustworthy

- **Target definition:** `observed_gross_sales_units` from valid outgoing transactions, with cancelled/returned units tracked **separately**; document alternative `net_units` accounting measure and reconciliation. No negative forecast target created from returns.
- **Panel:** `sku_id, week_start, gross_sales_units, return_units, active_flag`. Fill missing weeks with zeros only during a justified active selling period; avoid inventing zero sales before SKU launch or after its discontinuation.
- **Initial scope:** Pick a transparent ~20–50 active SKU cohort using rules fixed **before** inspecting model performance. Retain an intermittent segment in the evaluation; avoid choosing only good-looking outcomes.
- **Horizon:** At end of week `t`, predict week `t+1` and possibly weeks `t+1..t+4`. Choose **one unambiguous target**, either 1-week vector or 4-week cumulative, and document it. If direct multi-step forecasts: build separate horizon targets from permitted training observations; if recursive: feed predicted values at future steps, **never actual future targets**.
- **Features:** lag_1/4/8, appropriately shifted rolling aggregates, calendar features known at forecast time. Unit tests must prove the feature value at cutoff `t` stays unchanged when later rows change.
- **Validation:** rolling-origin/expanding cutoff for comparison, same origins and population for baselines vs ML; freeze final calendar window untouched. Baselines: last observed, moving average, seasonal-naive **if enough prior periods**; fallback when not.
- **Evaluation:** per horizon and SKU volume segment MAE, WAPE only where denominator valid, signed bias, optional MASE if defined. Intervals: empirical calibrated error ranges and report **realized coverage and width**, not wishful 95% guarantees. Cold-start flags are preferable to false precision.
- **Simulator:** simple periodic order-up-to/reorder-point under fixed synthetic opening inventory, lead time, costs and observed-sales-derived demand proxy. Paired policy comparisons use the *same* seeded demand scenarios and time convention; do not claim causal business savings.

## 3A. Risk register and small safeguards

| Risk | Concrete failure input or condition | Required behavior / verification |
|---|---|---|
| False demand target | Returns, credit notes and inactive weeks mistaken for nonnegative demand | Invoice reconciliation and active-calendar tests; target called **observed sales** only |
| Future leakage | Change week `t+1` after building features for cutoff `t` | Features at `t` remain byte-for-byte/numerically unchanged; train/test split by date |
| Unfair comparison | Baseline and CatBoost use different weeks, SKUs or observed horizons | Exactly matching rolling origins/cohort; test final latest-date window never selected against |
| Weak/intermittent SKU metric | All-zero week, WAPE denominator zero, insufficient seasonality | Report undefined metrics as null with reason; fallback and count poor-performing cohorts |
| Simulator accounting & inflated impact | Zero demand, long lead time, negative assumed costs, mismatched demand paths | Test stock/order balance and paired demand; reject invalid scenarios; label all cost/service outcomes simulated |

**Data contract:** exact UCI source/license/hash; columns and cancellations/returns rules; frozen SKU cohort and active-period policy; `sku_id, week_start, gross_sales_units, returns_units, active_flag`. No unobserved on-hand stock or stockout truth is inferred. Explicit weekly cutoff and horizon convention.

## 4. Seven-day build plan

### Day 1 — Data contract and realistic buyer question (~8 h)
- [ ] Source UCI Online Retail II; record DOI/URL, licensing, checksum, coverage, schema.
- [ ] Profile negative quantities, cancellations, dates, missing SKUs and duplicate invoice lines.
- [ ] Define observed-sales target, return reconciliation and how to select ~20–50 SKUs.
- [ ] Record assumptions we **cannot** infer (true demand, stockouts, lead time, costs).
- [ ] Write minimal one-page design; avoid generating API/dashboard ahead of valid data.

**Evidence:** audited counts, source ledger, fixed cohort rules, 2 important data tests.

### Day 2 — Correct SKU-week panel and no future leakage (~8 h)
- [ ] Implement deterministic invoice -> week aggregate with active-period zero policy.
- [ ] Write pure lag and rolling feature functions tied to exact `as_of_week`.
- [ ] Define 1-week prediction and optional 4-week horizon **without future leakage**.
- [ ] Tests: negative returns handled, missing weeks, future-row perturbation doesn't change historical features.
- [ ] Keep raw row transformations in one module, not a custom ETL framework.

**Evidence:** panel summary, feature table, passing leakage tests.

### Day 3 — Baselines + backtest (~8 h)
- [ ] Create rolling forecast origins and an untouched latest-date holdout.
- [ ] Implement three simple baselines, including seasonal fallback for insufficient history.
- [ ] Compute MAE/WAPE/bias per horizon/origin and by SKU activity, with denominator safeguards.
- [ ] Save a benchmark and chart for an intermittent SKU; never hide bad segments.

**Evidence:** reproducible baseline table, split/origin manifest, zero-division tests.

### Day 4 — One ML candidate and defensible intervals (~8–9 h)
- [ ] Train CatBoost with as-of features and fixed bounded hyperparameters; no huge search.
- [ ] Compare against the same baselines on **identical origins** and select on development data only.
- [ ] Build empirical residual interval from legally held-out errors; check coverage/width on development folds.
- [ ] Save one selected artifact with model/config/data metadata and missing-history fallback rule.
- [ ] Test score consistency after save/load.

**Evidence:** actual development metrics, interval diagnostic, artifact parity.

### Day 5 — Hypothetical reorder-policy simulator (~7–9 h)
- [ ] Define time units (week vs supplier lead-time days), initial stock, costs, reorder trigger and assumed demand.
- [ ] Implement **one** transparent scenario function and compare baseline vs candidate policy under paired data.
- [ ] Validate mass balance, nonnegative inventory/order constraints, extreme lead time, and zero demand.
- [ ] Show service/cost trade-off *under assumptions*; explicitly print simulation warning with every result.
- [ ] Refuse recommendations when SKU data don't meet minimum history quality.

**Evidence:** tested simulator with one hand-computed example, documented assumptions.

### Day 6 — Thin service, API and one planner screen (~8–9 h)
- [ ] Implement one `ForecastService` loading artifacts and using tested feature logic.
- [ ] Provide `/forecast`, `/inventory-scenario`, `/health`; validate horizon, SKU, lead time, stock and costs.
- [ ] Single Streamlit page with SKU chart, forecast/baseline, measured interval coverage and hypothetical cost sliders.
- [ ] Show one real valid request and one bad request, no mocked success response.
- [ ] Add reliable local launch instructions and a passing smoke test; Docker only if actually useful and tested.

**Evidence:** end-to-end transaction -> saved model -> forecast -> policy scenario; screenshots authentic.

### Day 7 — Locked assessment and engineering review (~8–9 h)
- [ ] Open untouched calendar test; publish MAE/WAPE/bias and interval coverage by horizon/segment.
- [ ] Re-run from fresh checkout, including source acquisition/prepare/train/evaluate and API smoke test.
- [ ] Produce succinct case study: problem, why forecasting is hard, findings, limits, simulated decision example.
- [ ] Test invalid/cold-start paths, remove dead features, unnecessary abstractions and charts.
- [ ] Draft a 90–120-second walkthrough script; record the real video during the joint portfolio pass, using only verified hypothetical inventory labels.

**Evidence:** reproducible results, measured metrics and full limitations; no engineering-verification claim if checks fail.

## 4A. Four milestones mapped to the seven days

| Milestone / timing | Working slice | Exit evidence / gate |
|---|---|---|
| **M0 — Trusted observed-sales panel (Days 1–2)** | Source contract, returns/cancellation reconciliation, active SKU/week panel, cutoff-safe lags | Audit totals, deterministic panel fixture and future-perturbation test; G0/G1 |
| **M1 — Forecast evidence (Days 3–4)** | Rolling-origin baselines vs one candidate, measured interval diagnostics | Matching-origin result table, segment errors, zero-volume WAPE case; G2 |
| **M2 — Useful decision demo (Days 5–6)** | Paired policy simulator, saved scorer, real API and one planner | Hand-checked stock ledger, scenario assumptions, real valid/invalid HTTP, shared UI logic; G3/G4 |
| **M3 — Independent acceptance (Day 7)** | Locked calendar holdout, fresh-install run, CI if useful, case study draft | Final measured metrics and genuine logs, owner scope ledger; G5/G6 |

Do **not** add ERP, databases, task queues or multi-location hierarchies as evidence of maturity.

## 5. Acceptance matrix: requirements → actual tests → evidence

All statuses start `NOT_STARTED`. Proposed commands and paths do not prove they exist yet. Keep artifacts machine-readable when possible.

| ID | Requirement / claim | Acceptance check to implement/run | Evidence artifact | Status | Owner |
|---|---|---|---|---|---|
| S-01 | Source, rights and invoice semantics | Raw schema/license/checksum; hand-fixture with sale/cancel/return and reconciled totals | `reports/source_ledger.md`, `reports/invoice_audit.json` | NOT_STARTED | Builder |
| S-02 | Correct SKU/week panel | `uv run pytest -q tests/test_data.py`; zero-only-during-active test, impossible negative target rejected | `reports/panel_profile.json`, fixture output | NOT_STARTED | Builder |
| S-03 | No future leakage | `uv run pytest -q tests/test_leakage.py`; changing rows after cutoff leaves past features fixed | `reports/leakage_checks.json` | NOT_STARTED | Builder |
| S-04 | Valid comparative rolling backtest | `uv run python scripts/train.py`; same origins/cohorts vs all baselines; date-final holdout untouched | `reports/backtest_dev.csv`, `reports/split_manifest.json` | NOT_STARTED | Builder |
| S-05 | Error/interval honesty | MAE, WAPE where defined, signed bias, interval coverage/width, intermittent segment | `reports/forecast_metrics_dev.json`, `reports/interval_checks.json` | NOT_STARTED | Builder |
| S-06 | Deterministic simulator & paired policies | `uv run pytest -q tests/test_inventory.py`; hand-calculated mass balance, seeded identical-demand comparison | `reports/simulator_example.json`, scenario assumptions | NOT_STARTED | Builder |
| S-07 | Working API/one-page planner | `uv run pytest -q tests/test_api.py`; localhost real `/forecast`, `/inventory-scenario`, `/health`; invalid request returns 422/appropriate 4xx | `reports/http_smoke.json`, authentic screenshot | NOT_STARTED | Builder + owner for screenshot |
| S-08 | Frozen date-final result | `uv run python scripts/evaluate.py --split holdout`; metric table by activity/horizon; no observed cost-savings claim | `reports/holdout_metrics.json`, `docs/case_study.md` | NOT_STARTED | Builder |
| S-09 | Repro & independent checks | Fresh checkout `uv sync --frozen`, `uv run pytest -q`; actual CI logs and source acquisition steps | `reports/acceptance.md`, CI URL/log | NOT_STARTED | Builder + owner |
| S-10 | Owner scope/publication sign-off | Record horizon deviation and rights; video status is not confused with video file | `docs/decisions.md`, `reports/acceptance.md` | NOT_STARTED | Owner |

**Critical fixtures:** one small invoice with a return/cancellation; a SKU with zero active weeks and unknown start; future-week target perturbation; all-zero WAPE denominator; 1-week leading scenario and a long-lead-time scenario; invalid negative cost/stock; single-vs-service forecast match. Do not create a broad fake retail data generator to compensate for missing source data.

**Runbook to implement/verify by M3:**

```bash
uv sync --frozen
uv run pytest -q
uv run python scripts/prepare.py
uv run python scripts/train.py
uv run python scripts/evaluate.py --split holdout
uv run uvicorn stockpilot.api:app --host 127.0.0.1 --port 8766
# Separate terminal: real requests from documented complete fixtures
curl -fsS http://127.0.0.1:8766/health
curl -sS -o /tmp/stockpilot-forecast.json -w '%{http_code}\n' -X POST \
  -H 'Content-Type: application/json' --data-binary @tests/fixtures/valid_forecast.json \
  http://127.0.0.1:8766/forecast
```

Do not claim a checked-off row until the actual program exits successfully, matches the stated expectation and leaves evidence. CI may validate fixture-based logic while owner-run source-data evaluation verifies actual benchmark results; distinguish them.

**Stop-ship:** time leakage, negative gross observed sales target from returns, mismatched origin comparison, real-demand/stockout claims, simulator accounting failure, hidden hypothetical costs or unresolved P0 errors.

## 6. Reproducibility, independent review and release gates

**Runtime:** Select one supported Python/pandas-or-Polars/CatBoost set; pin the project-specific lockfile. ModelRescue's environment and 120-request benchmark do not define acceptance here. Save source checksum, cohort rule, feature cutoff, seeds, environment and commit in `reports/acceptance.md`. A fresh checkout must reproduce preparation, backtest, saved forecast, API and inventory scenario with declared inputs.

**One engineering review:** trace invoice→panel→cutoff→backtest→forecast→simulation→API; check leakage, observed-sales vs demand claims, deterministic mass balance and valid error paths. P0 = leakage/accounting bug or claims of real impact; P1 = MMD workflow unavailable; P2 = visual polish. Run targeted checks after each fix and one full suite at the end.

**Independent evidence:** Actual GitHub Actions run or independent owner Ubuntu execution verifies full scenario; if CI runs only toy fixtures, label it fixture verification rather than full UCI backtest. Port and output state isolated; record network/download failures separately from application failures. Docker is optional; no untested deployment claims.

**Gates:** G0 scope, G1 target+schema correctness, G2 rolling-window/statistical integrity, G3 clean executable workflow, G4 simulator edge cases/HTTP errors, G5 independent checked logs, G6 README/case study+honest screenshots, G7 owner approval/rights. Use statuses `NOT_STARTED`, `IMPLEMENTED`, `VERIFIED`, `QUALIFIED`, `BLOCKED`, `DEFERRED_APPROVED` (only recorded owner approval), `N/A` with reason. Record exact commands/results in `reports/acceptance.md`.

`ENGINEERING_VERIFIED` requires agreed MMD evidence. `PORTFOLIO_READY` also needs rights/attribution, approved scope, real demo, client-facing proof links and owner release sign-off; batch these portfolio details after finishing the four engineering projects.

## 7. Client-facing case study and resume handoff

**Headline:** *Observed-sales forecasting with rolling-origin evaluation and explicitly simulated inventory decisions.* Case study must expose at least one difficult SKU/zero week, actual baseline comparison, measured coverage, assumptions and simulator limitations. Screenshots/video must be real, not mockups. Do not convert simulated savings to a percentage of realized business improvement.

**Resume placeholder:** “Created a reproducible SKU/week sales forecasting pipeline from [attributed source], compared [measured baselines] against [selected ML model] under rolling-origin evaluation, and built a validated scenario tool for hypothetical replenishment.” Fill data/metrics only after tests and final holdout.

## 8. New-chat handoff — StockPilot after LiftLens

Upload this plan and the ModelRescue maturity handoff. Initial prompt:

> Build **StockPilot V3** using its source-specific MMD, not ModelRescue's architecture. First confirm observed sales vs latent demand, invoice cancellations/returns policy, cohort/horizon approval and scope ledger. Provide 4 small milestones and start M0 with exact dataset-source audit + one hand-fixture reconciliation test. Preserve a single service object, pure data/feature/simulation functions and a one-page planner. Test as-of leakage and paired mass balance; compare identical rolling origins. Every scenario value is hypothetical. Execute real tests, preserve logs and distinguish fixture CI from full real-data evidence. Stop engineering when MMD is independently verified; portfolio video/rights are handled in a later joint pass.
