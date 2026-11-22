# M3 review — final engineering evidence and release gates

## Implemented now (fixture verification only)

- Locked one-step-ahead final holdout evaluation with original 12-week UCI split and verified model/panel fingerprints (`scripts/evaluate.py`, `src/stockpilot/evaluation.py`).
- Frozen model/interval/cohort, matched baseline and ML rows, segment counts including zero-scored cohorts, interval coverage and width. No model fitting, retuning or interval recalibration on the holdout.
- Historical holdout coverage in API/dashboard only when metadata/model/panel digests agree; older artifacts do not gain false independent coverage.
- Generated case study from actual reports only (`scripts/case_study.py`) and acceptance runner that executes pytest and checks saved real evidence (`scripts/accept.py`).
- 5 new holdout tests including future-target perturbation and stale-artifact rejection.

## Limitations that must remain visible

- Source only measures positive gross observed sales; true unconstrained demand, stockouts and inventory unknown.
- The 30-SKU frozen cohort is not representative of cold-start, sparse or all products; report both selected and actually scored SKU/weeks.
- Development had 17 scored intermittent pairs, all observed targets zero; CatBoost lost to MA4 there. Independent holdout may have no eligible intermittent pairs. No generalization claim.
- Fixed historical one-step model does not provide a multi-step demand forecast. Using prior observed holdout weeks as lags is permissible **only** for one-step rolling evaluation.
- Empirical residual radius is development-calibrated; holdout coverage describes that specific historical sample, not a coverage guarantee.
- Inventory comparison is a seeded hypothetical scenario with a demand proxy; cost deltas are not business savings.
- Pip dependency deprecation warnings do not fail tests but should be tracked.

## Acceptance and external-review distinction

- M3 locally reproducible: run `uv sync`, `pytest`, `evaluate`, real API smoke, case-study generator and `accept.py` on the owner's real UCI data; record logs and output artifacts.
- `LOCAL_CHECKS_PASSED` from the runner is **not** `ENGINEERING_VERIFIED`: independent fresh install and review must examine errors, coverage and any odd data semantics.
- `PORTFOLIO_READY` additionally requires source rights/attribution, explicit owner scope/horizon approval, genuine screen/video, accurate Upwork claims and sign-off.
- GitHub publication is intentionally deferred until the owner approves the final project bundle. CI checks only fixture paths and cannot certify full UCI scoring.

**Stop-ship:** leakage, altered selected method after opening holdout, incorrect inventory balances, misleading savings claims, broken valid/invalid HTTP, mismatched artifact fingerprints, missing source rights.
