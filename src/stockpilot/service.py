"""One artifact-backed forecast service shared by FastAPI and Streamlit."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

from catboost import CatBoostRegressor
import numpy as np
import pandas as pd

from stockpilot.features import MODEL_FEATURES, make_asof_features
from stockpilot.inventory import Scenario, compare_policies


class UnknownSKU(ValueError):
    pass


class UnsupportedForecast(ValueError):
    pass


class ForecastService:
    """Serve only the frozen M1 cutoff, not arbitrary re-trained historical dates."""

    def __init__(self, *, panel_path: Path, reports_dir: Path, artifacts_dir: Path):
        metadata = json.loads((artifacts_dir / "metadata.json").read_text())
        interval = json.loads((reports_dir / "interval_checks.json").read_text())
        self.backtest = pd.read_csv(reports_dir / "backtest_dev.csv", dtype={"sku_id": "string"}, parse_dates=["week_start", "target_week"])
        self.cohort = pd.read_csv(reports_dir / "frozen_cohort.csv", dtype={"sku_id": "string"})
        self.panel = pd.read_csv(panel_path, dtype={"sku_id": "string"}, parse_dates=["week_start"])
        checksum = hashlib.sha256(panel_path.read_bytes()).hexdigest()
        if metadata.get("input_panel_sha256") != checksum:
            raise ValueError("Prepared source panel does not match trained artifact checksum; rerun train.py")
        if metadata.get("method") != interval.get("chosen_method"):
            raise ValueError("Interval and artifact method mismatch")
        self.metadata = metadata
        self.interval = interval
        self.cutoff = pd.Timestamp(metadata["trained_through_week"])
        self.method = metadata["method"]
        self.cohort_skus = set(self.cohort["sku_id"].astype(str))
        self.eligible_skus = set(metadata["eligible_skus_at_cutoff"])
        self.panel_asof = self.panel.loc[self.panel["week_start"].le(self.cutoff)].copy()
        if self.panel_asof.empty or self.panel_asof["week_start"].max() != self.cutoff:
            raise ValueError("As-of panel does not include frozen artifact cutoff")
        self.features = make_asof_features(self.panel_asof)
        self.features = self.features.loc[self.features["week_start"].eq(self.cutoff)].set_index("sku_id", drop=False)
        self.model = None
        if self.method == "catboost":
            self.model = CatBoostRegressor()
            self.model.load_model(str(artifacts_dir / "model.cbm"))
        elif self.method not in {"baseline_last", "baseline_ma4", "baseline_seasonal"}:
            raise ValueError(f"Unknown selected method: {self.method}")
        self.radius = float(interval["residual_radius_units"])
        if not np.isfinite(self.radius) or self.radius < 0:
            raise ValueError("Bad saved interval radius")
        # Only display independent holdout coverage when the evaluation is for
        # this exact trained artifact and source panel. No automatic retuning.
        self.holdout_coverage = None
        self.holdout_sample_n = None
        holdout_file = reports_dir / "holdout_metrics.json"
        if holdout_file.is_file():
            candidate = json.loads(holdout_file.read_text())
            model_path = artifacts_dir / "model.cbm"
            model_sha = hashlib.sha256(model_path.read_bytes()).hexdigest() if self.method == "catboost" else None
            metadata_sha = hashlib.sha256((artifacts_dir / "metadata.json").read_bytes()).hexdigest()
            if (
                candidate.get("status") == "HOLDOUT_EVALUATED"
                and candidate.get("panel_sha256") == checksum
                and candidate.get("artifact_metadata_sha256") == metadata_sha
                and candidate.get("model_sha256") == model_sha
                and candidate.get("selected_method_frozen_on_development") == self.method
            ):
                self.holdout_coverage = candidate["intervals"]["overall"]["realized_coverage"]
                self.holdout_sample_n = candidate["intervals"]["overall"]["n"]

    def overview(self) -> dict:
        return {
            "chosen_method": self.method, "as_of_week": self.cutoff.date().isoformat(),
            "forecast_target_week": (self.cutoff + pd.DateOffset(weeks=1)).date().isoformat(),
            "cohort_count": len(self.cohort_skus), "eligible_for_next_week": len(self.eligible_skus),
            "demo_is_pre_holdout": True,
        }

    def history(self, sku_id: str, weeks: int = 32) -> list[dict]:
        if sku_id not in self.cohort_skus:
            raise UnknownSKU(f"SKU {sku_id} is not in the frozen cohort")
        data = self.panel_asof.loc[self.panel_asof["sku_id"].eq(sku_id)].sort_values("week_start").tail(weeks)
        return [
            {"week_start": r.week_start.date().isoformat(), "gross_sales_units": int(r.gross_sales_units),
             "assumed_active": bool(r.active_flag)}
            for r in data.itertuples(index=False)
        ]

    def backtest_for_sku(self, sku_id: str) -> list[dict]:
        if sku_id not in self.cohort_skus:
            raise UnknownSKU(f"SKU {sku_id} is not in the frozen cohort")
        data = self.backtest.loc[self.backtest["sku_id"].eq(sku_id)].sort_values("target_week")
        return [
            {"target_week": r.target_week.date().isoformat(), "observed_units": float(r.target_sales),
             "baseline_ma4_units": float(r.baseline_ma4), "selected_method_units": float(getattr(r, self.method))}
            for r in data.itertuples(index=False)
        ]

    def forecast(self, sku_id: str, as_of_week: str, horizon_weeks: int = 1) -> dict:
        if sku_id not in self.cohort_skus:
            raise UnknownSKU(f"SKU {sku_id} is not in frozen cohort")
        if horizon_weeks != 1:
            raise UnsupportedForecast("Only 1-week-ahead observed-sales forecasts are evaluated")
        if as_of_week != self.cutoff.date().isoformat():
            raise UnsupportedForecast(f"Only frozen as_of_week={self.cutoff.date().isoformat()} is supported")
        if sku_id not in self.eligible_skus:
            raise UnsupportedForecast(f"SKU {sku_id} inactive or without enough as-of history; no supported forecast")
        if sku_id not in self.features.index:
            raise ValueError("Eligible SKU missing at saved cutoff")
        row = self.features.loc[[sku_id]]
        if not row["eligible_asof"].all() or not row[MODEL_FEATURES].notna().all(axis=None):
            raise ValueError("Artifact eligibility inconsistent with as-of features")
        trailing = self.panel_asof.loc[self.panel_asof["sku_id"].eq(sku_id)].sort_values("week_start")
        tail = trailing["gross_sales_units"].tail(4).astype(float)
        base = float(tail.mean())
        if self.method == "catboost":
            selected = max(0.0, float(self.model.predict(row[MODEL_FEATURES])[0]))
        elif self.method == "baseline_last":
            selected = float(row["lag_1"].iloc[0])
        elif self.method == "baseline_ma4":
            selected = float(row["mean_4"].iloc[0])
        else:
            value = row["seasonal_52"].iloc[0]
            selected = float(row["mean_4"].iloc[0] if pd.isna(value) else value)
        return {
            "sku_id": sku_id, "as_of_week": as_of_week,
            "target_week": (self.cutoff + pd.DateOffset(weeks=1)).date().isoformat(),
            "horizon_weeks": 1, "target": "observed gross sales units (NOT latent demand)",
            "selected_method": self.method, "selected_forecast_units": round(selected, 4),
            "baseline_ma4_units": round(base, 4),
            "empirical_interval_lower_units": round(max(0.0, selected - self.radius), 4),
            "empirical_interval_upper_units": round(selected + self.radius, 4),
            "interval_nominal_coverage": self.interval["nominal_coverage"],
            "interval_dev_coverage_optimistic": self.interval["realized_development_coverage_optimistic"],
            "interval_independent_coverage": self.holdout_coverage,
            "interval_holdout_samples": self.holdout_sample_n,
            "warning": "Interval is calibrated on development; independent historical holdout coverage is measured when available, not guaranteed future coverage",
        }

    def scenario(self, sku_id: str, as_of_week: str, scenario: Scenario, horizon_weeks: int = 1) -> dict:
        prediction = self.forecast(sku_id, as_of_week, horizon_weeks)
        history = self.history(sku_id, weeks=16)
        sales = [r["gross_sales_units"] for r in history]
        if len(sales) < 8:
            raise UnsupportedForecast("Insufficient recent weeks for a scenario demand proxy")
        result = compare_policies(sales, prediction["baseline_ma4_units"], prediction["selected_forecast_units"], scenario)
        result["sku_id"] = sku_id
        result["as_of_week"] = as_of_week
        result["forecast"] = prediction
        result["baseline_method"] = "trailing_4_week_mean"
        result["candidate_method"] = self.method
        return result
