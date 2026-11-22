# StockPilot engineering constraints

This repository is a local-first Upwork portfolio prototype based on `docs/plan_v3.md`. Do not overengineer.

- Forecast target is weekly **observed gross positive sales**, NOT latent demand. Source does not reveal inventory, supplier lead time or actual stockouts.
- Keep UCI provenance/license/checksum and returns, cancellation, overlap, duplicate and active-period policy auditable.
- Retain frozen 24 high-volume + 6 intermittent selection on initial 52 weeks; a 12-week final holdout is not available for tuning. Never adapt selection based on final metrics.
- One-week-ahead as-of features only. At target week t+1, only weeks ≤t may affect predictors. Train only before holdout.
- Holdout model, cohort and interval are frozen and verified with checksums; evaluation may use prior holdout **observed** sales as next week's lags, not future target values.
- Compare baselines and model on matching eligible SKU/weeks, report low-volume attrition and undefined WAPE honestly.
- Pure functions for invoice transformation, features and simulator; one loaded ForecastService for API and Streamlit. No databases, queues, ERP integrations or framework hierarchies.
- Both inventory policies share the identical seeded historical-sales demand proxy and hypothetical stock, lead time/cost assumptions. Never claim real savings or measured stockout impact.
- Keep real UCI workbooks and processed datasets out of Git. GitHub CI fixture testing is not a substitute for real owner-run evaluation.
- All outputs and labels must be supported by tested evidence. Project status is not `ENGINEERING_VERIFIED`/`PORTFOLIO_READY` without independent run and owner approval.
