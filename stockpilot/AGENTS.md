# StockPilot — local-first, scoped implementation rules

Work against `docs/plan_v3.md`. M0/M1 and M2 simulator, FastAPI + Streamlit code are implemented; real M2 execution and M3 final holdout/release remain.

- No fictitious demand, stockout, inventory, supplier costs or financial savings. Public UCI invoices show **observed sales** only; synthetic inventory numbers must be clearly labeled.
- Preserve deterministic sheet cutover and exact-line duplicate audit unless evidence justifies a versioned change. Never silently net negative returns into target.
- No future leakage: 1-week forecast at end t gets features <=t. Holdout last 12 complete weeks remains unread by M1 model training, cohort selection, calibration or scoring.
- Cohort freezes before developing models (first 52 complete weeks). Compare all candidates on identical SKU/origin rows, including weak/intermittent outcomes. Baselines can win.
- Do not report coverage as guaranteed. Development calibration/selection uses the same folds; only later holdout provides an independent measured result.
- Keep dependency set and architecture small, with pure data/features/simulator functions and one loaded ForecastService shared by API/Streamlit. No ERP, data warehouses, worker queues, or orchestration engines.
- Keep large original and processed data local. Preserve existing `data/raw` during updates. Pin and commit `uv.lock` when finishing the repo.
- No claims of `ENGINEERING_VERIFIED` or `PORTFOLIO_READY` without real data, acceptance logs, independent run and owner release authorization.
