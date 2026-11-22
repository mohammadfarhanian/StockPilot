# StockPilot M1 — implementation and reviewer notes

## Changes from M0

1. Fix pandas/NumPy weekday deprecation by casting integer weekday values and conservatively excluding an opening partial week, even if the first invoice falls on a Monday.
2. Add `reports/m0_reconciliation.json` verifying sale-SKU and gross-unit reconciliation against complete-week panel boundaries. It also retains source overlap / duplicate warnings.
3. Add `stockpilot.features.make_asof_features` with an explicit end-of-week cutoff contract, complete-week/duplicate assertions, lag_1/4/8, shifted-by-target trailing means and basic seasonal features.
4. Add `stockpilot.forecasting`: one frozen 24+6 cohort, time-based last-12-week holdout, expanding rolling-origin baselines vs CatBoost, segment MAE/WAPE/bias and residual intervals.
5. Add real `scripts/train.py`; outputs `frozen_cohort.csv`, `backtest_dev.csv`, `forecast_metrics_dev.json`, `interval_checks.json`, `split_manifest.json` and a saved pre-holdout method artifact.
6. Add targeted tests for future-value perturbation, frozen cohort, invalid panel, WAPE denominator zero, identical candidate/origin comparisons, actual CLI execution and native CatBoost artifact parity.

## Critical statistical choices and limitations

- **Cohort**: selection from first 52 historical weeks, active as-of selection; development forecasts start after that cutoff. This avoids looking into holdout values or future dev data when freezing SKU identities. It **conditions** the evaluation population on past selection-window activity, so the results do not generalize to cold-start/unselected products.
- **Evaluation population**: if a selected SKU is inactive at an as-of week, that point is omitted from *every* method. Do not condition eligibility on the target week activity: that would use future information. Attrition and skipped origins must be inspected. The 8-week activity proxy does not prove physical availability.
- **Seasonal fallback**: when a SKU has fewer than 52 weeks of history, seasonal-naive falls back to moving-average 4. `seasonal_fallback` is recorded per scored row.
- **Calibration**: a single development-residual radius, no iid/guaranteed 90% coverage assertions. Development coverage is not independent. M3 must test actual holdout coverage and report segment weaknesses.
- **Saved artifact**: for an M1 demo, only pre-holdout features and coefficients are saved. The `artifacts/model.cbm` file exists only when CatBoost wins development. Refit after M3 holdout analysis if a real latest-date inference service requires it, maintaining separate final metrics.
- **M0 source semantics**: 22,523 overlapping rows dropped by deterministic cutoff and 11,814 exact duplicates retained under the source policy; decisions require explicit independent source inspection before public claims. 32 fewer panel SKUs are plausible because boundary weeks were excluded, but rerun preparation to obtain the program's exact reconciliation.

## M1 acceptance checklist

- [ ] User ran `uv sync`, `uv run pytest -q`, `uv run python scripts/prepare.py`, `uv run python scripts/train.py` with the real UCI workbook.
- [ ] `m0_reconciliation.json` shows sale SKU difference and gross quantities reconcile.
- [ ] All 30 cohort SKUs were fixed using the first 52 weeks; inspect both segment rows and zero rates.
- [ ] Every backtest row has predictions for all four candidates, with `target_week` strictly earlier than holdout start.
- [ ] Development comparison includes more than one origin and at least one difficult intermittent SKU; inspect segment counts.
- [ ] Compare candidate MAE with baselines: if CatBoost loses, retain the baseline winner; no invented ML gain.
- [ ] All-zero observed-sales denominators are not reported as WAPE=0, and interval development coverage is labeled optimistic.
- [ ] Saved model (if any) has native save/load parity and input-panel SHA-256 metadata.
- [ ] Source cutover/duplicate policy reviewed; owner approves 1-week horizon.

**Status (at package creation):** fixture engineering tests passed, real-UCI M1 evaluation not run here, holdout untouched, M2 and M3 not implemented. `PORTFOLIO_READY` is false.
