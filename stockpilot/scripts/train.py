"""Run the M1 rolling-origin development comparison. Holdout is never scored."""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path

import pandas as pd

from stockpilot.forecasting import ForecastConfig, write_run


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--panel", type=Path, default=Path("data/processed/sku_week_panel.csv"))
    parser.add_argument("--reports", type=Path, default=Path("reports"))
    parser.add_argument("--artifacts", type=Path, default=Path("artifacts"))
    parser.add_argument("--selection-weeks", type=int, default=52)
    parser.add_argument("--holdout-weeks", type=int, default=12)
    parser.add_argument("--high-volume", type=int, default=24)
    parser.add_argument("--intermittent", type=int, default=6)
    parser.add_argument("--origin-step", type=int, default=4)
    parser.add_argument("--iterations", type=int, default=160)
    args = parser.parse_args()
    if not args.panel.is_file():
        parser.error(f"Missing {args.panel}; first run uv run python scripts/prepare.py --download")
    panel = pd.read_csv(args.panel, dtype={"sku_id": "string"}, parse_dates=["week_start"])
    if "active_flag" not in panel:
        parser.error("Panel has no active_flag")
    # Explicit boolean parse to avoid Python bool('False') == True.
    if not panel["active_flag"].isin([True, False]).all():
        parser.error("Panel active_flag must be true/false, not arbitrary strings")
    config = ForecastConfig(
        selection_weeks=args.selection_weeks, holdout_weeks=args.holdout_weeks,
        high_volume_skus=args.high_volume, intermittent_skus=args.intermittent,
        origin_step_weeks=args.origin_step, iterations=args.iterations,
    )
    digest = hashlib.sha256()
    with args.panel.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1 << 20), b""):
            digest.update(chunk)
    print(json.dumps(write_run(panel, args.reports, args.artifacts, config, panel_sha256=digest.hexdigest()), indent=2))
    print("M1 development evidence written. FINAL HOLDOUT NOT OPENED.")


if __name__ == "__main__":
    main()
