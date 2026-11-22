"""One Streamlit page that reuses the same service as the API.

Launch from repository root with `uv run streamlit run app.py` after M1 train.
"""

from pathlib import Path

import pandas as pd
import streamlit as st

from stockpilot.inventory import Scenario, MAX_SCENARIO_COST, MAX_SCENARIO_STOCK
from stockpilot.service import ForecastService, UnsupportedForecast

st.set_page_config(page_title="StockPilot — observed-sales planner", layout="wide")
st.title("StockPilot — observed-sales planning")
st.warning(
    "Historical transactions show observed sales, not true demand. Inventory, "
    "supplier delays, stockouts and costs below are HYPOTHETICAL simulations."
)


@st.cache_resource
def load_service() -> ForecastService:
    return ForecastService(
        panel_path=Path("data/processed/sku_week_panel.csv"),
        reports_dir=Path("reports"), artifacts_dir=Path("artifacts"),
    )


try:
    svc = load_service()
except (OSError, ValueError, KeyError) as err:
    st.error(f"Real trained artifacts are required. Run prepare.py and train.py first: {err}")
    st.stop()

summary = svc.overview()
st.caption(
    f"Frozen as-of {summary['as_of_week']} → forecast week {summary['forecast_target_week']} "
    f"| selected method: {summary['chosen_method']} | eligible: "
    f"{summary['eligible_for_next_week']} / {summary['cohort_count']} SKUs"
)

eligible = sorted(svc.eligible_skus & svc.cohort_skus)
unavailable = sorted(svc.cohort_skus - svc.eligible_skus)
sku_options = eligible + unavailable
sku = st.selectbox(
    "Product SKU (frozen cohort)", sku_options,
    format_func=lambda item: (
        f"{item} — forecast unavailable at frozen cutoff" if item in unavailable else item
    ),
)
st.caption(f"{len(eligible)} forecast-eligible SKUs; {len(unavailable)} remain viewable for audit only.")
history = pd.DataFrame(svc.history(sku, weeks=40))
if not history.empty:
    history["week_start"] = pd.to_datetime(history["week_start"])
    st.subheader("Historical gross observed sales (zero weeks shown)")
    st.line_chart(history.set_index("week_start")[["gross_sales_units"]])
    st.caption("Zero-sales weeks reflect an unverified activity proxy; product availability is unknown.")

back = pd.DataFrame(svc.backtest_for_sku(sku))
st.subheader("Comparable development backtest")
if not back.empty:
    back["target_week"] = pd.to_datetime(back["target_week"])
    st.line_chart(back.set_index("target_week")[["observed_units", "baseline_ma4_units", "selected_method_units"]])
else:
    st.info("No eligible development-origin forecasts for this SKU; do not infer forecasting accuracy.")

st.subheader("Frozen one-week forecast")
try:
    predicted = svc.forecast(sku, summary["as_of_week"])
except UnsupportedForecast as err:
    st.warning(str(err))
    st.info("Review historical zero weeks and backtest evidence above. Forecast and scenario are disabled for unsupported SKUs.")
    st.stop()

c1, c2, c3 = st.columns(3)
c1.metric("Selected method (units)", f"{predicted['selected_forecast_units']:.1f}")
c2.metric("MA(4) baseline (units)", f"{predicted['baseline_ma4_units']:.1f}")
c3.metric("Empirical interval (units)", f"{predicted['empirical_interval_lower_units']:.0f}–{predicted['empirical_interval_upper_units']:.0f}")
if predicted["interval_independent_coverage"] is None:
    st.caption("Nominal interval 90%. Development coverage is optimistic; independent holdout coverage has not been measured for this artifact.")
else:
    st.caption(
        f"Nominal interval 90%; measured independent historical holdout coverage: "
        f"{100 * predicted['interval_independent_coverage']:.1f}% across "
        f"{predicted['interval_holdout_samples']} eligible SKU/week predictions. "
        "This is not a guarantee of future demand coverage."
    )

st.subheader("What-if inventory scenario (not observed business impact)")
c1, c2, c3 = st.columns(3)
stock = c1.number_input("Assumed opening stock (units)", min_value=0, max_value=MAX_SCENARIO_STOCK, value=100)
lead = c2.slider("Assumed lead time (weeks)", min_value=1, max_value=12, value=2)
weeks = c3.slider("Simulation length (weeks)", min_value=2, max_value=12, value=8)
c4, c5, c6 = st.columns(3)
hold = c4.number_input("Assumed holding cost / unit-week", min_value=0.0, max_value=MAX_SCENARIO_COST, value=0.1)
short = c5.number_input("Assumed unmet-demand penalty / unit", min_value=0.0, max_value=MAX_SCENARIO_COST, value=3.0)
order = c6.number_input("Assumed fixed order fee", min_value=0.0, max_value=MAX_SCENARIO_COST, value=5.0)
seed = st.number_input("Demand resampling seed", min_value=0, max_value=2**32-1, value=27)
scenario = Scenario(
    opening_stock=int(stock), lead_time_weeks=int(lead), weeks=int(weeks),
    holding_cost_per_unit_week=float(hold), shortage_cost_per_unit=float(short),
    fixed_order_cost=float(order), seed=int(seed),
)
try:
    result = svc.scenario(sku, summary["as_of_week"], scenario)
except (ValueError, OverflowError, UnsupportedForecast) as err:
    st.error(f"Invalid or unsupported hypothetical scenario: {err}")
    st.stop()
st.warning(result["disclaimer"])
compare = pd.DataFrame({
    "policy": ["Moving-average baseline", "Selected forecast"],
    "simulated_unmet_units": [result["baseline_policy"]["simulated_unmet_units"], result["forecast_policy"]["simulated_unmet_units"]],
    "simulated_stockout_weeks": [result["baseline_policy"]["simulated_stockout_weeks"], result["forecast_policy"]["simulated_stockout_weeks"]],
    "hypothetical_total_cost": [result["baseline_policy"]["hypothetical_costs"]["total"], result["forecast_policy"]["hypothetical_costs"]["total"]],
}).set_index("policy")
st.dataframe(compare)
trajectory = pd.DataFrame({
    "week": list(range(1, weeks + 1)),
    "MA(4) ending stock": [r["ending_stock"] for r in result["baseline_policy"]["trajectory"]],
    "Selected forecast ending stock": [r["ending_stock"] for r in result["forecast_policy"]["trajectory"]],
})
st.line_chart(trajectory.set_index("week"))
with st.expander("Exact simulated assumptions and demand path"):
    st.json(result["assumptions"])
    st.write("Paired weekly demand proxy (units):", result["paired_demand_proxy_units"])
    st.caption("Static predicted rates; no mid-simulation reforecasting, procurement costs, or validated demand distribution.")
