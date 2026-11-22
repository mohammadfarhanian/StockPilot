"""Write one real-source, declared hypothetical paired simulation example."""
from __future__ import annotations

import json
from pathlib import Path

from stockpilot.inventory import Scenario
from stockpilot.service import ForecastService


def main() -> None:
    svc = ForecastService(panel_path=Path("data/processed/sku_week_panel.csv"),
                          reports_dir=Path("reports"), artifacts_dir=Path("artifacts"))
    sku = sorted(svc.eligible_skus)[0]
    out = svc.scenario(sku, svc.cutoff.date().isoformat(), Scenario())
    Path("reports/simulator_example.json").write_text(json.dumps(out, indent=2) + "\n")
    print(json.dumps({"sku_id": sku,
                      "baseline_hypothetical_cost": out["baseline_policy"]["hypothetical_costs"]["total"],
                      "candidate_hypothetical_cost": out["forecast_policy"]["hypothetical_costs"]["total"],
                      "paired_demand_weeks": len(out["paired_demand_proxy_units"]),
                      "disclaimer": out["disclaimer"]}, indent=2))


if __name__ == "__main__":
    main()
