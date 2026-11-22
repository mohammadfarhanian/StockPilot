# StockPilot — M3 real-evidence review (2026-11-22)

**Review basis:** uploaded owner reports from the November 22 real UCI run, M3 source updates,
and recalculation of `backtest_holdout.csv`. This is a review of saved evidence, **not** an
independent reproduction of the real source-to-model pipeline. No claim of release approval.

## Gate decisions

- **Local checks:** Passed on owner Ubuntu — 44 tests and all six real HTTP checks. The
  saved acceptance report says `LOCAL_CHECKS_PASSED`, not `ENGINEERING_VERIFIED`.
- **Model integrity:** Holdout report identifies the frozen development selection
  (`catboost`), panel/model hashes, and weekly rolling one-step targets. The upload
  does not include raw UCI data or binaries for independent re-execution.
- **Client documentation:** Corrected a real M3 case-study rendering defect: nested
  simulation costs were previously displayed as `undefined` because the generator
  read fields that exist only in the CLI print summary, not `simulator_example.json`.
  Added regression coverage and an acceptance gate comparing the case-study numbers
  against the saved scenario. Owner must regenerate case study and acceptance report.
- **External review:** Pending clean run with the owner's `uv.lock`, genuine UCI
  acquisition, artifact reproduction, UI, and hands-on accounting check.
- **Portfolio release:** Pending independent engineering check, rights/source
  attribution, client-facing screenshot and owner approval.

## Frozen test results, no further holdout tuning

Holdout target weeks 2011-09-12 to 2011-11-28. Each week is a separate one-week-ahead
prediction using only observations available through the prior week. The saved model was
not refitted; this is **not** a 12-week forecast from 2011-09-05.

| Method | MAE (units) | WAPE | Signed bias (prediction minus actual) |
|---|---:|---:|---:|
| Last observed | 274.65 | 60.2% | -7.05 |
| Four-week moving average | **239.07** | **52.4%** | -29.67 |
| Seasonal naive (fallback) | 517.03 | 113.3% | +311.10 |
| Frozen CatBoost | 242.22 | 53.1% | -154.50 |

The previously development-selected CatBoost is **1.3% worse** in holdout MAE
than the development-chosen moving-average baseline. Report this result; do not
switch the saved winner or re-tune CatBoost using holdout observations.

- Scored: 294 of 360 possible cohort-SKU/week pairs (81.7%).
- High-volume: 276 scored test pairs, 273 positive targets.
- Intermittent: 18 scored test pairs, **one** positive target. No credible claim
  of broad intermittent-demand accuracy is warranted.
- Empirical 90% residual interval: 262/294 held-out targets covered (89.1%),
  average interval width 736.20 units. Historical coverage is not a guarantee.
- Activity and zero sales are proxies; actual stockouts, available inventory,
  lead times, costs and latent demand are unobserved.
- All policy costs are hypothetical, from a paired seeded sales-proxy simulation.

## Documentation note

`reports/split_manifest.json` was written during development and retains the
`full_holdout_has_not_been_scored` snapshot flag. The *current* evaluation state
is in `reports/holdout_metrics.json`; do not rewrite the frozen development
manifest to conceal that sequence of events.

## Reviewer's first commands (after the owner shares a sanitized source archive)

```bash
uv sync --frozen
uv run pytest -q
uv run python scripts/prepare.py --download
uv run python scripts/train.py
uv run python scripts/simulate_example.py
uv run python scripts/evaluate.py --split holdout
uv run python scripts/case_study.py
```

The friend should independently validate one invoice-to-panel entry, cutoff-safe
features, one holdout error, one inventory ledger and the real API/UI, then record
approval or actionable defects. No production/financial improvement claims.
