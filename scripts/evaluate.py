"""Open the untouched final calendar holdout once; no retraining or tuning."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from stockpilot.evaluation import write_holdout


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--split", default="holdout", choices=["holdout"])
    parser.add_argument("--panel", type=Path, default=Path("data/processed/sku_week_panel.csv"))
    parser.add_argument("--reports", type=Path, default=Path("reports"))
    parser.add_argument("--artifacts", type=Path, default=Path("artifacts"))
    args = parser.parse_args()
    result = write_holdout(args.panel, args.reports, args.artifacts)
    info = {
        "status": result["status"],
        "model_frozen_before_holdout": result["selected_method_frozen_on_development"],
        "holdout_mae": result["errors"]["overall"][result["selected_method_frozen_on_development"]]["mae"],
        "reference_baseline": result["dev_selected_reference_baseline"],
        "reference_baseline_holdout_mae": result["errors"]["overall"][result["dev_selected_reference_baseline"]]["mae"],
        "mae_improvement_fraction": result["holdout_mae_improvement_vs_dev_chosen_baseline_fraction"],
        "interval_realized_coverage": result["intervals"]["overall"]["realized_coverage"],
        "holdout_scored_rows": result["population"]["scored_pairs"],
        "frozen_cohort_skus": result["population"]["frozen_cohort_skus"],
        "holdout_target_weeks": result["population"]["target_weeks"],
    }
    print(json.dumps(info, indent=2))
    print("Independent holdout report created. No real inventory savings claims; portfolio sign-off pending.")


if __name__ == "__main__":
    main()
