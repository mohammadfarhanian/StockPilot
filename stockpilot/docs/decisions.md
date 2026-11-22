# StockPilot decision and risk ledger

## M0 — observed-sales definitions

| Decision | Current rule | Qualification |
|---|---|---|
| Target | Positive paid non-cancellation merchandise units per SKU/week | Observed sales, not latent demand |
| Returns | Negative quantity lines recorded as return/cancellation units; no original-line linkage | Never infer proven physical returns or net into negative demand |
| Sheet cutover | Older worksheet before 2010-12-01, newer on/after that date | User's local UCI audit excluded 22,523 overlapped old-sheet rows; confirm source policy independently |
| Exact duplicates | Retain repeated identical source line records | 11,814 retained; same-source line identity cannot be confirmed without unique line IDs |
| SKU merchandise | Five digits optionally followed by A–Z | Proxy rule excludes fees and nonmatching product codes |
| Partial weeks | Exclude first and last source calendar weeks | M1 adds exact SKU/units reconciliation report |
| Active period | After first sale, eight successive zero-sale weeks presumed active; later no-sale weeks inactive until sale resumes | **Proxy only**, no real inventory/stockout observation |

User's 2026-11-22 M0 run processed the official workbook and showed 10 passing tests (8 deprecation warnings). It reported 4,704 paid-sale SKUs vs 4,672 full-week panel SKUs; `reports/m0_reconciliation.json` now checks the exact loss and total units when rerun. M1 still emitted 44 NumPy/pandas Timedelta warnings in the user run. M2 replaces affected date operations with offsets/day comparisons; user rerun pending.

## M1 — predeclared forecasting decisions

| Decision | Current rule | Qualification |
|---|---|---|
| Horizon | Direct one-week-ahead observed sales (`t+1`) | Owner 1-week-horizon acceptance pending |
| Cohort | First 52 complete calendar weeks, 24 top-volume and 6 high-zero-rate SKUs active as of selection week; deterministic rules in `freeze_cohort` | Owner may change only by logged, pre-evaluation decision; cold-start products excluded |
| Development vs holdout | Last 12 weeks untouched; development models fit at expanding four-week origins | User real M1 executed: first holdout week 2011-09-12; 273 development rows |
| Comparators | Last week, four-week average, seasonal-naive (falls back), CatBoost single candidate | Same origin/SKU/target rows; choose overall dev MAE winner, no tuning search |
| Weak-segment reporting | Segment MAE/WAPE/bias; WAPE null for zero denominator | Inactive as-of SKU not evaluated; unknown stockouts make zeros ambiguous |
| Prediction intervals | 90% nominal absolute residual radius calibrated on development | Development realized coverage is optimistic, not independent; verify holdout in M3 |
| Model artifact | Last pre-holdout cutoff, CatBoost native model only if CatBoost wins | Metadata saves feature config and input CSV digest; recheck full holdout later |
| GitHub | Local until M3 independent engineering acceptance and owner sign-off | Agreed workflow |

## Release gates

- G0 scope: provisional one-week MMD; owner approval outstanding
- G1 M0: local source preparation passed, totals reconciled; duplicate/cutover source-policy caveat outstanding
- G2 M1: real UCI development evaluation completed, 20 local tests; intermittents all-zero, 44 deprecation warnings, independent holdout/coverage outstanding
- G3/G4 M2 simulator/service: code and synthetic tests implemented; real Ubuntu API/UI checks pending
- G5 M3 final holdout and independent review: NOT_STARTED
- G6/G7 portfolio proof, attribution and release: NOT_STARTED

Do not treat fixture tests as proof of observed statistical accuracy, real stockout reduction or supplier decision value.

## M2 — documented hypothetical simulator/API scope

| Decision | Current rule | Qualification |
|---|---|---|
| Demand proxy | Seeded bootstrap of up to last 16 observed-sale weeks, using only cutoff data | Not latent demand; independent stockout or cost effects unknowable |
| Policies | Order-up-to, rate = MA4 vs selected M1 model, horizon lead+1 | Static rates, no recursive 8-week forecast or inventory optimization claim |
| Week accounting | Receipt, then order, then demand; orders delivered after integer lead weeks | Unmet sales are lost, no backlog, no opening pipeline |
| Cost | Hypothetical holding/week, penalty/unit unmet, fixed order fee | Procurement and terminal inventory valuation intentionally excluded |
| API | Frozen as-of week, one-week forecast only, 404/422/503 errors | Not a live multi-date forecast product |
| Weak SKUs | History/backtest accessible; current forecast rejected if inactive | 6 intermittents had no current cutoff eligibility in owner's M1 evidence |
| Holdout | Do not open final 12 weeks during M2 | M3 performs independent metrics |
