# StockPilot M1 evidence review → M2 engineering review

## Real UCI M1 results supplied by owner (2026-11-22)

- Ubuntu: `uv sync`, 20/20 tests, UCI `prepare.py`, `train.py` all completed.
- M0: full-week unit reconciliation exact (10,820,814); 32 sale SKUs appeared only in excluded boundary weeks. Fixed 2010-12-01 sheet cutover excludes 22,523 old-sheet records; 11,814 exact repeated lines retained. Product availability and cancellation linkage unverified.
- Frozen cohort: 24 high-volume + 6 intermittent (first 52 weeks through 2010-11-29). 11 development origins, 273 scored pairs. 12-week final holdout begins 2011-09-12, and was **not scored**.
- Development MAE (all same pairs): last week 295.406593; MA(4) 236.222527; seasonal 303.556777; CatBoost 199.344488 (15.6% lower than MA4).
- Development WAPE CatBoost 0.591855. This is **high**, and results do not demonstrate production-grade forecasting precision.
- High-volume: 256 scored rows, CatBoost MAE 212.524401 versus MA4 251.889648.
- Intermittent: **only 17** scored rows, **no positive observed-sales target** (all-zero denominator). CatBoost MAE 0.870510 vs baseline MA4 0.294118. A weak-segment failure, not a success story. Of 30 frozen SKUs, only 24 eligible for the final pre-holdout cutoff; the six intermittent SKUs are no longer eligible. M2 deliberately rejects unsupported SKU forecasts.
- Global symmetric absolute-residual interval: 90% nominal; width on dev 732.34 units, optimistic dev coverage 90.1099%; independent holdout coverage remains unknown.
- Original M1 dependencies emitted 44 NumPy/pandas Timedelta deprecation warnings. In M2, integer week/date arithmetic uses DateOffset and day-based gap checks. Requires Ubuntu rerun to confirm zero warnings on user's installed NumPy.

**Decision:** M1 is sufficiently defensible to build the bounded M2 historical demo, **with qualifications**. It is **not independently fully accepted** for intermittent demand, production accuracy, interval reliability or release. Do not retune cohort against development/holdout results without a new documented protocol.

## M2 implemented checks

- `inventory.py`: pure weekly stock ledger, arrivals, inventory-position orders, lost/unmet demand accounting, cost components, zero-demand null fill rate, lead times 1–12 weeks, deterministic paired seed.
- `service.py`: a single saved-artifact-backed forecasting service for API and dashboard; validates source SHA and only forecasts frozen pre-holdout cutoff with eligible SKU. Uses only pre-holdout data for features/demand proxy.
- `api.py`: health, forecast, hypothetical scenario; 4xx validation and 503 for missing artifacts.
- `app.py`: one Streamlit page, observed-sales history with active-zero caution, aligned backtest, forecast bounds, stock trajectory, hypothetical inputs/outputs.
- `scripts/smoke_http.py`: six genuine HTTP checks against a running API.
- `scripts/simulate_example.py`: real-artifact hypothetical example, writes simulated demands and stock ledger.
- `reports/evaluation_population_audit.json`: reports weak-cohort attrition/positive-target counts when `train.py` is rerun.
- Fixture checks on builder's environment: unit tests, synthetic fitted-model service tests, actual live localhost HTTP protocol. **No real-UCI API/UI validation yet.**

## Deferred until M3

- The untouched date-final 12-week holdout and independent interval coverage/width.
- Independent Ubuntu application health, real screenshot, owner usability check and full fresh-checkout reproduction.
- A one-page business-facing case study and Upwork portfolio package.
- Commit a locally regenerated `uv.lock`; this ZIP cannot include a lock generated under the user's exact installed environment.
- Decide whether 1-week-only horizon and missing forecast support for intermittent SKUs are acceptable for final scope. Otherwise re-scope before making public claims.

**Status:** `M2_IMPLEMENTED_FIXTURE_TESTED`, not `ENGINEERING_VERIFIED`, not `PORTFOLIO_READY`.
