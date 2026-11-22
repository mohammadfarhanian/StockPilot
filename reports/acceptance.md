# StockPilot M3 — local engineering acceptance

- Generated UTC: 2026-11-22T13:24:29.530235+00:00
- OS: Linux-7.0.0-43-generic-x86_64-with-glibc2.43
- Python: 3.13.16
- Result: **LOCAL_CHECKS_PASSED**
- Pytest command: `/home/mohammad/mohammad/stockpilot/.venv/bin/python -m pytest -q` — PASS
- Source/holdout/model/HTTP evidence checked against saved local files
- HTTP smoke contract and API/service/model fingerprints checked against the current files
- Full UCI results were generated on the local owner machine, not in fixture-only CI
- No claim of `ENGINEERING_VERIFIED` until independent clean run
- No claim of `PORTFOLIO_READY` until owner scope, rights, demo and publication approval
- Human Streamlit review: owner reported OK in conversation (no independent screenshot evidence in this report)
- GitHub CI: not run or verified at this stage

## Issues blocking local acceptance

- None found in the checks performed (independent review still required)

## Known qualifications

- Exact duplicate invoice rows retained; source linkage unresolved
- Product activity/zero weeks are inferred, not observed inventory
- Historical observed-sales targets are not latent demand
- The intermittent evaluation population is limited and may perform poorly
- Calibration interval has no future coverage guarantee
- All inventory costs and policy outcomes are hypothetical
- Unvalidated dependency deprecation warnings, if any, are documented by pytest output

## Next review

Independent friend: run from clean extracted directory using the provided UCI acquisition and locked dependencies,
trace one invoice-to-week row, check the untouched holdout and paired stock ledger, and review the UI.
Stop-ship if leakage, accounting imbalance, false real-impact claims, or broken API paths are found.
