# StockPilot — observed-sales forecasting and hypothetical inventory planning

**Portfolio case study; historical evaluation, not production or real inventory-impact evidence.**

## Client problem and scope

A retailer wants weekly product sales estimates to support planning and to explore how
different assumed replenishment rules behave under the **same simulated sales-proxy path**.
Actual inventory, supplier lead times, stockouts and latent demand are unknown.

## Source and preparation

- UCI Online Retail II, Chen (2012), DOI: https://doi.org/10.24432/C5CG6D (CC BY 4.0).
- 1,067,371 raw invoice rows; 21,220 return/cancellation rows tracked separately.
- 4,672 full-calendar SKUs, 407,390 weekly rows; 113,779 zero-sales weeks within *assumed* active periods.
- Exact invoice-line duplicates are retained because true source line identity is unknown.
- Target: gross positive **observed sales units**; not unconstrained demand.

## Validation design and results

- Freeze a high-volume + intermittent cohort using only an early calendar selection window.
- Select a model among last-value, 4-week moving average, seasonal-naive (fallback), and CatBoost
  on matched rolling development origin/SKU pairs. No large hyperparameter search.
- Holdout target weeks: **2011-09-12 through 2011-11-28**.
- **One-week-ahead rolling holdout**: later predictions may use previously observed test-period weeks
  as lag features; no model refitting, interval recalibration or method selection on test outcomes.
- Preselected method: **catboost**; reference baseline chosen in development: **baseline_ma4**.
- Development MAE: selected **199.34**, reference **236.22** sales units.
- Untouched calendar holdout MAE: selected **242.22**, reference **239.07** sales units.
- Holdout signed forecast bias (prediction − actual): **-154.50** units.
- Holdout WAPE: **53.1%**; WAPE undefined for all-zero-target subsets.
- Holdout MAE improvement over development-chosen baseline: **-1.3%** (negative means the selected method is worse).
- Calibrated empirical interval nominal level **90.0%**; realized holdout coverage **89.1%** on **294** eligible predictions, mean interval width **736.20** units.
- Only **294** of **360** possible frozen-cohort SKU/week test pairs were eligible.

### Performance by SKU segment

| Segment | Test pairs | Positive targets | Selected MAE | Selected WAPE | Interval coverage |
|---|---:|---:|---:|---:|---:|
| high_volume | 276 | 273 | 257.98 | 53.1% | 88.4% |
| intermittent | 18 | 1 | 0.63 | 1133.4% | 100.0% |

**Interpretation:** segment results are conditional on being eligible at forecast origin.
Do not claim generalization to sparse, cold-start or inactive SKUs. Empirical interval coverage
on a historical holdout is not a future statistical guarantee.

## Inventory policy demonstration — simulation only

Two deterministic, paired order-up-to policies compare a moving-average rate
with the selected forecast rate. They share exactly the same seeded historical-sales
bootstrap demand proxy, opening stock, lead time and *hypothetical* costs.
A local example for SKU `15036` produced hypothetical baseline cost **7,407.40** and selected-policy cost **6,510.60**, over **8** simulated weeks.
Scenario assumptions: opening stock **100 units**, lead time **2 weeks**, holding cost **0.10 per unit/week**, shortage penalty **3.00 per unit**, fixed order fee **5.00 per order** (all hypothetical, currency not specified).
These numbers are **not measured savings or real stockout reductions**.
They depend on assumptions and omit procurement costs, actual service levels and supplier behavior.

## Deliverable and verification limits

- One reproducible local preparation/training/evaluation path, a small FastAPI service,
  and one Streamlit planner screen sharing the saved scoring service.
- Rejected scenarios include unknown SKU, negative stock, and unsupported horizons.
- Local test and smoke evidence are separate from independent CI and human UI review.
- Source attribution is mandatory; owner release approval and independently reproduced logs
  are required before calling this portfolio-ready.
