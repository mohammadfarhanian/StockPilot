"""Paired, transparent weekly *hypothetical* inventory-policy simulation.

Observed historical sales are only a demand *proxy*. This module has no
observed inventory, stockout, lost-sales, supplier or cost evidence.
"""

from __future__ import annotations

from dataclasses import dataclass
from math import ceil, isfinite
from numbers import Real

import numpy as np

MAX_SCENARIO_STOCK = 1_000_000
MAX_SCENARIO_COST = 1_000_000.0

DISCLAIMER = (
    "SIMULATION ONLY: demand is resampled historical observed sales; opening stock, "
    "lead time, costs and supplier behavior are hypothetical. No real savings "
    "or stockout reduction is measured."
)


@dataclass(frozen=True)
class Scenario:
    opening_stock: int = 100
    lead_time_weeks: int = 2
    weeks: int = 8
    holding_cost_per_unit_week: float = 0.10
    shortage_cost_per_unit: float = 3.0
    fixed_order_cost: float = 5.0
    seed: int = 27

    def validate(self) -> None:
        if isinstance(self.opening_stock, bool) or not isinstance(self.opening_stock, int) or not 0 <= self.opening_stock <= MAX_SCENARIO_STOCK:
            raise ValueError(f"opening_stock must be an integer in [0,{MAX_SCENARIO_STOCK}]")
        if isinstance(self.lead_time_weeks, bool) or not isinstance(self.lead_time_weeks, int) or not 1 <= self.lead_time_weeks <= 12:
            raise ValueError("lead_time_weeks must be an integer in [1,12]")
        if isinstance(self.weeks, bool) or not isinstance(self.weeks, int) or not 2 <= self.weeks <= 12:
            raise ValueError("weeks must be an integer in [2,12]")
        if isinstance(self.seed, bool) or not isinstance(self.seed, int) or not 0 <= self.seed <= 2**32 - 1:
            raise ValueError("seed must be a uint32 integer")
        for field in ("holding_cost_per_unit_week", "shortage_cost_per_unit", "fixed_order_cost"):
            x = getattr(self, field)
            if isinstance(x, bool) or not isinstance(x, Real) or not isfinite(float(x)) or not 0 <= x <= MAX_SCENARIO_COST:
                raise ValueError(f"{field} must be finite and in [0,{MAX_SCENARIO_COST:g}]")


def demand_proxy(history: list[int] | np.ndarray, weeks: int, seed: int) -> list[int]:
    """Bootstrap weekly *observed sales* from a fixed recent as-of history."""
    past = np.asarray(history)
    if past.ndim != 1 or len(past) < 8 or not np.isfinite(past.astype(float)).all():
        raise ValueError("At least eight finite historical weeks are needed")
    if np.any(past < 0) or np.any(past != np.floor(past)):
        raise ValueError("Historical observed sales must be nonnegative integers")
    return np.random.default_rng(seed).choice(past.astype(int)[-16:], size=weeks, replace=True).tolist()


def simulate_policy(demand: list[int], weekly_rate: float, scenario: Scenario) -> dict:
    """Order-up-to policy, arrivals at start of week, no same-week delivery.

    Place an order at the start of each week *after* scheduled receipts and
    *before* demand. The order arrives at the start of week (t + lead_time).
    Unmet demand is lost (not backordered). End-stock holding and unfilled
    demand penalties plus a fixed order fee are charged each week.
    """
    scenario.validate()
    if len(demand) != scenario.weeks or any(isinstance(x, bool) or not isinstance(x, int) or x < 0 for x in demand):
        raise ValueError("Demand path must contain one nonnegative integer per simulated week")
    if not isfinite(float(weekly_rate)) or weekly_rate < 0:
        raise ValueError("Expected weekly rate must be finite and nonnegative")
    target = ceil(weekly_rate * (scenario.lead_time_weeks + 1))
    stock = scenario.opening_stock
    pipeline: dict[int, int] = {}
    trajectory: list[dict] = []
    holding_total = shortage_total = order_total = 0.0
    ordered_units = sold_total = unmet_total = 0
    for week in range(1, scenario.weeks + 1):
        arriving = pipeline.pop(week, 0)
        available = stock + arriving
        position = available + sum(pipeline.values())
        order = max(0, target - position)
        if order:
            pipeline[week + scenario.lead_time_weeks] = pipeline.get(week + scenario.lead_time_weeks, 0) + order
        sold = min(available, demand[week - 1])
        unmet = demand[week - 1] - sold
        stock = available - sold
        holding = stock * scenario.holding_cost_per_unit_week
        shortage = unmet * scenario.shortage_cost_per_unit
        order_fee = scenario.fixed_order_cost if order else 0.0
        holding_total += holding
        shortage_total += shortage
        order_total += order_fee
        ordered_units += order
        sold_total += sold
        unmet_total += unmet
        if stock < 0 or available + 0 != sold + stock:
            raise AssertionError("Inventory mass balance failure")
        trajectory.append({
            "week": week, "received_units": arriving, "available_units": available,
            "demand_proxy_units": demand[week - 1], "sold_units": sold,
            "simulated_unmet_units": unmet, "ending_stock": stock,
            "ordered_units": order, "in_transit_units": sum(pipeline.values()),
        })
    total_demand = sum(demand)
    if not all(isfinite(total) for total in (holding_total, shortage_total, order_total)):
        raise ValueError("Scenario cost arithmetic overflow; reduce scenario inputs")
    return {
        "policy_weekly_rate": float(weekly_rate), "order_up_to_units": target,
        "trajectory": trajectory, "simulated_demand_units": total_demand,
        "simulated_fulfilled_units": sold_total, "simulated_unmet_units": unmet_total,
        "simulated_stockout_weeks": sum(t["simulated_unmet_units"] > 0 for t in trajectory),
        "simulated_fill_rate": sold_total / total_demand if total_demand else None,
        "total_ordered_units": ordered_units, "ending_inventory_units": stock,
        "outstanding_orders_units": sum(pipeline.values()),
        "hypothetical_costs": {
            "holding": round(holding_total, 4), "unmet_demand": round(shortage_total, 4),
            "fixed_orders": round(order_total, 4),
            "total": round(holding_total + shortage_total + order_total, 4),
        },
    }


def compare_policies(history: list[int], baseline_weekly_rate: float, model_weekly_rate: float, scenario: Scenario) -> dict:
    scenario.validate()
    demand = demand_proxy(history, scenario.weeks, scenario.seed)
    baseline = simulate_policy(demand, baseline_weekly_rate, scenario)
    model = simulate_policy(demand, model_weekly_rate, scenario)
    assert [r["demand_proxy_units"] for r in baseline["trajectory"]] == [r["demand_proxy_units"] for r in model["trajectory"]]
    return {
        "disclaimer": DISCLAIMER,
        "assumptions": {
            "opening_stock": scenario.opening_stock,
            "lead_time_weeks": scenario.lead_time_weeks,
            "weeks": scenario.weeks,
            "holding_cost_per_unit_week": scenario.holding_cost_per_unit_week,
            "shortage_cost_per_unit": scenario.shortage_cost_per_unit,
            "fixed_order_cost": scenario.fixed_order_cost,
            "seed": scenario.seed,
            "demand_proxy": "seeded bootstrap of last 16 as-of weeks of observed sales (or fewer if >=8)",
            "inventory_timing": "receipts and orders at week start, no same-week delivery; lost unmet demand",
            "cost_scope": "holding, simulated shortage penalty and fixed order fee only; not purchasing costs",
            "policy": "static forecast rate; order-up-to ceil(rate * (lead_time_weeks + 1))",
        },
        "paired_demand_proxy_units": demand,
        "baseline_policy": baseline,
        "forecast_policy": model,
        "hypothetical_cost_difference_forecast_minus_baseline": round(
            model["hypothetical_costs"]["total"] - baseline["hypothetical_costs"]["total"], 4
        ),
    }
