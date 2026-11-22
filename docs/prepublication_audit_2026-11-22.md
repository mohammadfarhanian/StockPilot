# StockPilot — focused pre-publication engineering audit

**Audit date:** 2026-11-22  
**Scope:** source reconstructed from the owner's M0 starter, M1/M2/M3 updates, M2 HTTP hotfix, M3 case-study fix, and separately uploaded real UCI M3 evidence. The exact current Ubuntu directory was not mounted here; unrelated local edits cannot be assessed.  
**Verdict:** fixes applied and fixture tests passing; **real-owner re-verification and independent clean checkout still required**. Not yet `ENGINEERING_VERIFIED` or `PORTFOLIO_READY`.

## Reproduction evidence

- Reconstructed pre-audit source: **44 passing fixture tests** using `PYTHONPATH=src pytest -q`.
- After this patch: **51 passing fixture tests** using the same command; source and scripts compile.
- New smoke checks exercised against a running **synthetic-fixture FastAPI process**: six expected real HTTP outcomes (200/200/200/404/422/422), checking response content, not only status. A request with `holding_cost_per_unit_week=1e308` now gets HTTP 422.
- Recomputed owner real-UCI held-out row-level MAEs and bias from `backtest_holdout.csv`: 294 rows, 12 unique target weeks, no duplicate SKU/target rows; scores agree with `holdout_metrics.json`. Interval: 262/294 = 89.1156%, reported as 89.1%.
- **Not performed in this environment:** independent full UCI workbook-to-model reproduction, `uv sync --frozen` using the owner's local `uv.lock`, GitHub Actions, and independent Streamlit visual review.

## Findings, severity and corrections

| Severity | Finding | Correction / status |
|---|---|---|
| P1 | A finite but enormous assumed cost (e.g. `1e308`) passed API validation and produced infinity in simulator costs, risking an HTTP 500 or non-JSON response | **Fixed.** Bounded synthetic opening stock and individual cost inputs (1,000,000 units), enforced in API, core validation and Streamlit, with 422 regression tests; cost-overflow guard added |
| P1 | HTTP smoke treated matching status codes as success even if response lacked a forecast, paired simulation or hypothetical-impact warning | **Fixed.** Checks the minimum response contract and paired demand; saves metadata, model, API and service fingerprints |
| P1 | The acceptance gate trusted potentially stale HTTP results after a model or source change | **Fixed.** Requires the smoke report to match current artifact/model and API/service source SHA-256 hashes; regenerate smoke evidence after this patch |
| P2 | `.gitignore` did not protect common `.env` files and private key formats | **Fixed.** Expanded ignore rules. Still manually inspect staged files for private content |
| P2 | Reviewer ZIP created using unrestricted `zip -r` contained `__pycache__` and `.pyc` files | **Fixed.** Added `scripts/make_review_zip.py` and packaging tests to include the lockfile, code, docs, reports and CI but exclude caches, dataset, artifacts, local env and common secrets |
| P2 | Project description still mentioned M2; README started with instructions for applying an intermediate M3 archive; decision ledger contained historical pending gates without an up-to-date summary | **Fixed.** Clean-clone instructions and current-status ledger added; past milestone records preserved as history |
| P2 | Streamlit SKU picker could open first on an ineligible SKU, disabling the main demo | **Fixed.** Eligible SKU IDs appear first; inactive frozen cohort IDs remain available for audit with an explicit label |

## Scientifically important qualifications — intentionally not changed

- Source is **observed positive merchandise sales**, not uncensored customer demand; inventory, lead times and real stockouts were not observed.
- The cohort is a fixed 30-SKU selection, not a cross-retailer generalization test. Just 294 of 360 holdout pairs were eligible; the intermittent segment has 18 predictions and only one positive target.
- The development-selected CatBoost model has holdout MAE **242.221257** versus moving-average baseline **239.073129**. Thus CatBoost was about **1.3% worse**, not better, on the frozen calendar test. **Do not tune against the holdout.**
- Observed-sales-based simulated inventory costs are **hypothetical**. No actual financial savings or service improvements are measured.
- The 90% nominal empirical interval has **89.1% realized historical coverage**, not a distribution-free or future guarantee.
- This is a historical **one-week rolling** test over a 12-week period; it is not a 12-week-ahead single-origin forecast.
- Legacy pandas/Starlette deprecation warnings may appear in the owner's environment. No need for speculative dependency upgrades solely to silence warnings.

## Owner acceptance sequence after applying the patch

1. `uv sync --frozen` and `uv run pytest -q`.
2. **Restart the local Uvicorn server** after changes to API code; run `uv run python scripts/smoke_http.py` to regenerate the fingerprinted evidence.
3. `uv run python scripts/simulate_example.py`, then `uv run python scripts/case_study.py`, then `uv run python scripts/accept.py` (expect `LOCAL_CHECKS_PASSED`). There is no need to retrain or re-evaluate the already-opened test to apply these bounded simulation/release changes.
4. Inspect Streamlit after restarting it; verify default selection is an eligible SKU, controls work, and hypothetical labels are visible.
5. `uv run python scripts/make_review_zip.py --output ~/Downloads/StockPilot_Reviewer_Clean.zip` and examine included files before sharing. Keep `uv.lock`.
6. Independently run a clean checkout + full UCI source-to-report workflow and GitHub fixture-only CI; record reviewer comments and owner release approval. Public Upwork publication remains a separate decision.

**Stop-ship:** evidence source/model mismatch, failed forecast/simulator HTTP contract, inventory mass-balance failure, time leakage, claims of observed cost savings, leaked secrets/data, or a case study that misrepresents the frozen holdout.
