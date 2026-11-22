"""Create a client-facing case study only from actual saved run evidence."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
from math import isfinite


def j(path: Path) -> dict:
    return json.loads(path.read_text())


def n(value, places: int = 2) -> str:
    return "undefined" if value is None else f"{value:,.{places}f}"


def percent(value) -> str:
    return "undefined" if value is None else f"{100 * value:.1f}%"


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--reports", type=Path, default=Path("reports"))
    parser.add_argument("--output", type=Path, default=Path("docs/case_study.md"))
    args = parser.parse_args()
    reports = args.reports
    audit = j(reports / "invoice_audit.json")
    profile = j(reports / "panel_profile.json")
    dev = j(reports / "forecast_metrics_dev.json")
    hold = j(reports / "holdout_metrics.json")
    intervals = hold["intervals"]
    chosen = hold["selected_method_frozen_on_development"]
    reference = hold["dev_selected_reference_baseline"]
    h = hold["errors"]
    # simulate_example.py saves the full API response, not its printed summary.
    # Fail on a missing/malformed example rather than publishing "undefined" costs.
    sim = j(reports / "simulator_example.json")
    try:
        baseline_cost = float(sim["baseline_policy"]["hypothetical_costs"]["total"])
        forecast_cost = float(sim["forecast_policy"]["hypothetical_costs"]["total"])
        simulated_weeks = len(sim["paired_demand_proxy_units"])
        assumptions = sim["assumptions"]
        simulated_sku = str(sim["sku_id"])
    except (KeyError, TypeError, ValueError) as exc:
        raise ValueError("simulator_example.json has an unexpected schema; rerun scripts/simulate_example.py") from exc
    if simulated_weeks < 1 or not simulated_sku or not all(
        isfinite(x) and x >= 0 for x in (baseline_cost, forecast_cost)
    ):
        raise ValueError("simulator_example.json contains invalid simulated outputs")
    md = [
        "# StockPilot — observed-sales forecasting and hypothetical inventory planning",
        "",
        "**Portfolio case study; historical evaluation, not production or real inventory-impact evidence.**",
        "",
        "## Client problem and scope",
        "",
        "A retailer wants weekly product sales estimates to support planning and to explore how",
        "different assumed replenishment rules behave under the **same simulated sales-proxy path**.",
        "Actual inventory, supplier lead times, stockouts and latent demand are unknown.",
        "",
        "## Source and preparation",
        "",
        "- UCI Online Retail II, Chen (2012), DOI: https://doi.org/10.24432/C5CG6D (CC BY 4.0).",
        f"- {audit['cutover']['total_raw_rows']:,} raw invoice rows; "
        f"{audit['line_kinds']['return_or_cancellation']:,} return/cancellation rows tracked separately.",
        f"- {profile['sku_count']:,} full-calendar SKUs, {profile['panel_rows']:,} weekly rows; "
        f"{profile['assumed_active_zero_sales_weeks']:,} zero-sales weeks within *assumed* active periods.",
        "- Exact invoice-line duplicates are retained because true source line identity is unknown.",
        "- Target: gross positive **observed sales units**; not unconstrained demand.",
        "",
        "## Validation design and results",
        "",
        "- Freeze a high-volume + intermittent cohort using only an early calendar selection window.",
        "- Select a model among last-value, 4-week moving average, seasonal-naive (fallback), and CatBoost",
        "  on matched rolling development origin/SKU pairs. No large hyperparameter search.",
        f"- Holdout target weeks: **{hold['first_target_week']} through {hold['last_target_week']}**.",
        "- **One-week-ahead rolling holdout**: later predictions may use previously observed test-period weeks",
        "  as lag features; no model refitting, interval recalibration or method selection on test outcomes.",
        f"- Preselected method: **{chosen}**; reference baseline chosen in development: **{reference}**.",
        f"- Development MAE: selected **{n(dev['overall'][chosen]['mae'])}**, reference **{n(dev['overall'][reference]['mae'])}** sales units.",
        f"- Untouched calendar holdout MAE: selected **{n(h['overall'][chosen]['mae'])}**, reference **{n(h['overall'][reference]['mae'])}** sales units.",
        f"- Holdout signed forecast bias (prediction − actual): **{n(h['overall'][chosen]['bias'])}** units.",
        f"- Holdout WAPE: **{percent(h['overall'][chosen]['wape'])}**; WAPE undefined for all-zero-target subsets.",
        f"- Holdout MAE improvement over development-chosen baseline: "
        f"**{percent(hold['holdout_mae_improvement_vs_dev_chosen_baseline_fraction'])}** "
        "(negative means the selected method is worse).",
        f"- Calibrated empirical interval nominal level **{percent(intervals['nominal_coverage'])}**; "
        f"realized holdout coverage **{percent(intervals['overall']['realized_coverage'])}** "
        f"on **{intervals['overall']['n']}** eligible predictions, mean interval width "
        f"**{n(intervals['overall']['mean_interval_width_units'])}** units.",
        f"- Only **{hold['population']['scored_pairs']}** of "
        f"**{hold['population']['possible_pairs']}** possible frozen-cohort SKU/week test pairs were eligible.",
        "",
        "### Performance by SKU segment",
        "",
        "| Segment | Test pairs | Positive targets | Selected MAE | Selected WAPE | Interval coverage |",
        "|---|---:|---:|---:|---:|---:|",
    ]
    for segment, selected in hold["population"]["segments"].items():
        if segment not in h["segments"]:
            md.append(f"| {segment} | 0 (from {selected['selected_skus']} selected SKUs) | 0 | not evaluated | not evaluated | not evaluated |")
            continue
        metrics = h["segments"][segment][chosen]
        seg_interval = intervals["segments"][segment]
        md.append(
            f"| {segment} | {metrics['n']} | "
            f"{selected['positive_target_rows']} | "
            f"{n(metrics['mae'])} | {percent(metrics['wape'])} | "
            f"{percent(seg_interval['realized_coverage'])} |"
        )
    md += [
        "",
        "**Interpretation:** segment results are conditional on being eligible at forecast origin.",
        "Do not claim generalization to sparse, cold-start or inactive SKUs. Empirical interval coverage",
        "on a historical holdout is not a future statistical guarantee.",
        "",
        "## Inventory policy demonstration — simulation only",
        "",
        "Two deterministic, paired order-up-to policies compare a moving-average rate",
        "with the selected forecast rate. They share exactly the same seeded historical-sales",
        "bootstrap demand proxy, opening stock, lead time and *hypothetical* costs.",
    ]
    md += [
        f"A local example for SKU `{simulated_sku}` produced hypothetical "
        f"baseline cost **{n(baseline_cost)}** and selected-policy cost "
        f"**{n(forecast_cost)}**, over **{simulated_weeks}** simulated weeks.",
        f"Scenario assumptions: opening stock **{assumptions['opening_stock']} units**, "
        f"lead time **{assumptions['lead_time_weeks']} weeks**, holding cost "
        f"**{n(assumptions['holding_cost_per_unit_week'])} per unit/week**, "
        f"shortage penalty **{n(assumptions['shortage_cost_per_unit'])} per unit**, "
        f"fixed order fee **{n(assumptions['fixed_order_cost'])} per order** "
        f"(all hypothetical, currency not specified).",
    ]
    md += [
        "These numbers are **not measured savings or real stockout reductions**.",
        "They depend on assumptions and omit procurement costs, actual service levels and supplier behavior.",
        "",
        "## Deliverable and verification limits",
        "",
        "- One reproducible local preparation/training/evaluation path, a small FastAPI service,",
        "  and one Streamlit planner screen sharing the saved scoring service.",
        "- Rejected scenarios include unknown SKU, negative stock, and unsupported horizons.",
        "- Local test and smoke evidence are separate from independent CI and human UI review.",
        "- Source attribution is mandatory; owner release approval and independently reproduced logs",
        "  are required before calling this portfolio-ready.",
        "",
    ]
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text("\n".join(md), encoding="utf-8")
    print(f"Case study created from saved evidence: {args.output}")


if __name__ == "__main__":
    main()
