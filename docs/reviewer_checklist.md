# StockPilot — independent review checklist

**Goal:** decide whether the real-data implementation is defensible for an Upwork project showcase. Fixture tests and an owner's successful local run do not substitute for independent verification.

Record run date, commit, Python, `uv --version`, source checksum and exact commands. Raise defects as P0 (wrong/leaky evaluation, simulator accounting bug, misleading real impact), P1 (broken promised workflow), or P2 (presentation/documentation).

- [ ] Fresh checkout, committed `uv.lock`, `uv sync --frozen`, `uv run pytest -q` succeed on Ubuntu. No private dataset/trained model accidentally committed.
- [ ] Source attribution to Chen (2012), UCI Online Retail II (CC BY 4.0), DOI and SHA-256 verified. Invoice cutover/returns/cancellations/duplicates/zero-price rules inspected against examples.
- [ ] One manually traced invoice sale/return matches a weekly panel row and its audit. No negative gross-sales labels; zero weeks only under documented, unverified activity proxy.
- [ ] Frozen cohort criteria inspect only early weeks, and selection is not altered after development/holdout observations.
- [ ] One-week-ahead features use observations through end-of-origin week only; changing later weeks cannot change earlier predictions. Label held-out truth is never a predictor.
- [ ] Baselines and selected CatBoost use identical target SKU/week rows. Report skipped/ineligible and intermittent SKUs, undefined WAPE and signed bias.
- [ ] No fitted model, selected method, interval calibration or hyperparameters are changed based on holdout. Saved artifact hash matches report.
- [ ] Independently recalculate a holdout row's error and interval coverage, check score summary and widths. Report failure cases honestly.
- [ ] Hand-calculate one simulator week's arrivals, orders, sold/unmet, ending inventory and costs; check identical seeded demand paths under both policies.
- [ ] Verify large synthetic cost and opening-stock inputs receive HTTP 422 rather than producing Infinity or a server error.
- [ ] Test real FastAPI `/health`, `/forecast`, `/inventory-scenario`, unknown SKU, invalid negative stock and horizon, not mocked TestClient-only evidence.
- [ ] Confirm real `reports/http_smoke.json` includes forecast/simulation response-contract checks and model/API/service fingerprints matching the submitted source.
- [ ] Streamlit SKU history, backtest, frozen forecast and hypothetical scenario controls work on the local saved model; no false real stockout/cost savings.
- [ ] `reports/acceptance.md` distinguishes verified local evidence vs external approval; case study and screenshots show true runs, not mockups.
- [ ] Inspect tracked files and the clean reviewer ZIP for caches, datasets, credentials, local `.env` files, private keys and untracked binaries.
- [ ] Owner signs off the chosen **one-week horizon**, source rights/attribution, honest claims and public publication. Record decision/date.

**Release outcome:** `BLOCKED`, `ENGINEERING_VERIFIED` (independent engineering tests), or `PORTFOLIO_READY` (also rights, screenshots/video, scope approval and owner release sign-off). Explain every exception. Do not use `DEFERRED_APPROVED` without an owner decision record.
