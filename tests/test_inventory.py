from dataclasses import replace

import pytest

from stockpilot.inventory import DISCLAIMER, Scenario, compare_policies, demand_proxy, simulate_policy


def test_hand_computed_inventory_and_mass_balance():
    # lead 1, rate 2 -> target 4. Week1 order=2, sell=2, week2 receive 2,
    # week2 order=2, sell=3; week3 receive 2, sell=0.
    s = Scenario(opening_stock=2, lead_time_weeks=1, weeks=3,
        holding_cost_per_unit_week=1, shortage_cost_per_unit=10, fixed_order_cost=5)
    result = simulate_policy([2, 3, 0], 2.0, s)
    rows = result["trajectory"]
    assert [r["received_units"] for r in rows] == [0, 2, 2]
    assert [r["ending_stock"] for r in rows] == [0, 0, 2]
    assert [r["ordered_units"] for r in rows] == [2, 2, 2]
    assert [r["simulated_unmet_units"] for r in rows] == [0, 1, 0]
    assert result["hypothetical_costs"]["total"] == 27  # end-stock 2 + shortage 10 + fees 15
    assert s.opening_stock + sum(r["received_units"] for r in rows) == result["simulated_fulfilled_units"] + result["ending_inventory_units"]


def test_identical_demand_proxy_and_determinism():
    scenario = Scenario(weeks=8, opening_stock=10, seed=44)
    left = compare_policies([0, 3, 6, 1, 8, 0, 2, 7], 3, 6, scenario)
    right = compare_policies([0, 3, 6, 1, 8, 0, 2, 7], 3, 6, scenario)
    assert left == right
    assert left["baseline_policy"]["trajectory"] != left["forecast_policy"]["trajectory"]
    assert left["paired_demand_proxy_units"] == [r["demand_proxy_units"] for r in left["baseline_policy"]["trajectory"]]
    assert left["paired_demand_proxy_units"] == [r["demand_proxy_units"] for r in left["forecast_policy"]["trajectory"]]
    assert "SIMULATION ONLY" in left["disclaimer"]


def test_long_lead_time_and_zero_demand():
    scenario = Scenario(opening_stock=0, lead_time_weeks=12, weeks=3)
    result = simulate_policy([5, 3, 1], 4, scenario)
    assert result["simulated_unmet_units"] == 9
    assert result["ending_inventory_units"] == 0
    assert all(r["received_units"] == 0 for r in result["trajectory"])
    zero = simulate_policy([0, 0, 0], 0, scenario)
    assert zero["simulated_fill_rate"] is None  # undefined, not misleading 100%
    assert zero["hypothetical_costs"]["total"] == 0


@pytest.mark.parametrize("change", [
    {"opening_stock": -1}, {"lead_time_weeks": 0}, {"weeks": 15},
    {"holding_cost_per_unit_week": -0.1}, {"shortage_cost_per_unit": float("nan")},
    {"fixed_order_cost": float("inf")}, {"seed": -5},
    {"opening_stock": 1_000_001}, {"holding_cost_per_unit_week": 1e308},
])
def test_bad_scenario_rejected(change):
    scenario = replace(Scenario(), **change)
    with pytest.raises(ValueError):
        scenario.validate()


def test_negative_demand_and_too_little_history_rejected():
    with pytest.raises(ValueError):
        simulate_policy([1, -1], 2, Scenario(weeks=2))
    with pytest.raises(ValueError):
        demand_proxy([2, 4], 8, 27)
