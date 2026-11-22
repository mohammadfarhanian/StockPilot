"""Locked one-step-ahead *calendar holdout* evaluation of the preselected model.

The selected model, cohort, cutoff and empirical interval radius all come from
saved development artifacts. There is no training, tuning or recalibration here.
For holdout target week W, predictors may use observed sales through W-1 only.
This is rolling one-step evaluation, NOT a 12-week-ahead forecast from one date.
"""

from __future__ import annotations

from dataclasses import asdict
import hashlib
import json
from pathlib import Path

from catboost import CatBoostRegressor
import numpy as np
import pandas as pd

from stockpilot.features import MODEL_FEATURES, make_asof_features
from stockpilot.forecasting import (
    ForecastConfig, PREDICTIONS, baseline_predictions, candidates,
    metric_table, timeline,
)

BASELINE_METHODS = ("baseline_last", "baseline_ma4", "baseline_seasonal")


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as infile:
        for block in iter(lambda: infile.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def coverage(actual: pd.Series, predicted: pd.Series, radius: float) -> dict:
    if not np.isfinite(radius) or radius < 0:
        raise ValueError("Calibration radius must be finite and nonnegative")
    a = np.asarray(actual, dtype=float)
    p = np.asarray(predicted, dtype=float)
    if len(a) == 0 or not np.isfinite(a).all() or not np.isfinite(p).all():
        raise ValueError("Coverage needs nonempty finite observed and predicted values")
    lower, upper = np.maximum(0.0, p - radius), p + radius
    return {
        "n": len(a),
        "covered": int(((a >= lower) & (a <= upper)).sum()),
        "realized_coverage": round(float(((a >= lower) & (a <= upper)).mean()), 6),
        "mean_interval_width_units": round(float((upper - lower).mean()), 6),
    }


def _read_json(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def evaluate_locked_holdout(
    *, panel_path: Path, reports_dir: Path, artifacts_dir: Path
) -> tuple[dict, pd.DataFrame]:
    """Validate frozen metadata and score every eligible one-week holdout target.

    Returns a JSON-ready report and aligned prediction rows. The caller persists
    results only after all integrity checks succeed.
    """
    metadata_file = artifacts_dir / "metadata.json"
    meta = _read_json(metadata_file)
    split = _read_json(reports_dir / "split_manifest.json")
    dev = _read_json(reports_dir / "forecast_metrics_dev.json")
    interval = _read_json(reports_dir / "interval_checks.json")
    config = ForecastConfig(**meta["config"])
    config.validate()
    method = meta["method"]
    if method not in PREDICTIONS:
        raise ValueError("Unknown frozen forecast method")
    if split["config"] != asdict(config):
        raise ValueError("Development split/config mismatch")
    if dev["selected_method"] != method or interval["chosen_method"] != method:
        raise ValueError("Development-selected method / calibration mismatch")
    if not split["full_holdout_has_not_been_scored"]:
        raise ValueError("Expected original development-only split manifest")
    panel_digest = sha256(panel_path)
    if meta.get("input_panel_sha256") != panel_digest or split.get("input_panel_sha256") != panel_digest:
        raise ValueError("Prepared panel differs from frozen trained artifact/split; rerun train.py")
    panel = pd.read_csv(panel_path, dtype={"sku_id": "string"}, parse_dates=["week_start"])
    if not panel["active_flag"].isin([True, False]).all():
        raise ValueError("Panel active_flag must be boolean")
    weeks, selected_cutoff, holdout = timeline(panel, config)
    last_development = weeks[-config.holdout_weeks - 1]
    if any([
        split["selection_cutoff"] != selected_cutoff.date().isoformat(),
        split["first_holdout_week"] != holdout.date().isoformat(),
        split["last_holdout_week"] != weeks[-1].date().isoformat(),
        split["last_development_week"] != last_development.date().isoformat(),
        meta["trained_through_week"] != last_development.date().isoformat(),
        meta["next_target_week"] != holdout.date().isoformat(),
    ]):
        raise ValueError("Frozen dates do not match prepared panel calendar")

    cohort = pd.read_csv(reports_dir / "frozen_cohort.csv", dtype={"sku_id": "string"})
    if cohort["sku_id"].duplicated().any() or set(cohort["sku_id"]) != set(meta["cohort_skus"]):
        raise ValueError("Frozen cohort does not match trained artifact")
    if not cohort["segment"].isin(["intermittent", "high_volume"]).all():
        raise ValueError("Unexpected cohort segment")
    if len(cohort) != config.high_volume_skus + config.intermittent_skus:
        raise ValueError("Frozen cohort size mismatch")

    # Exactly 12 target dates in the default run; predictions start at the last
    # dev week and end at the penultimate holdout week, using as-of-only features.
    origins = weeks[-config.holdout_weeks - 1 : -1]
    target_weeks = weeks[-config.holdout_weeks :]
    feature_frame = make_asof_features(panel)
    data = baseline_predictions(candidates(feature_frame, cohort))
    data = data.loc[
        data["week_start"].isin(origins)
        & data["target_week"].isin(target_weeks)
    ].copy()
    if data.empty:
        raise ValueError("No eligible holdout-origin predictions")
    if data["target_week"].nunique() != config.holdout_weeks:
        raise ValueError("Some holdout weeks have no eligible cohort SKUs; report cannot claim complete weekly evaluation")
    if data[["sku_id", "target_week"]].duplicated().any():
        raise AssertionError("Duplicate holdout SKU/target pair")
    if not data["target_week"].eq(data["week_start"] + pd.DateOffset(weeks=1)).all():
        raise AssertionError("Holdout target must be precisely one week after its cutoff")
    if not data["target_week"].ge(holdout).all() or not data["target_week"].le(weeks[-1]).all():
        raise AssertionError("Holdout predictions must be inside reserved calendar dates")

    artifact_model_path = artifacts_dir / "model.cbm"
    model_hash = None
    if method == "catboost":
        model_hash = sha256(artifact_model_path)
        model = CatBoostRegressor()
        model.load_model(str(artifact_model_path))
        data["catboost"] = np.maximum(0, model.predict(data[MODEL_FEATURES]).astype(float))
    else:
        # A baseline winner does not need the CatBoost model. Avoid inventing
        # one; the winning baseline remains exactly as frozen on development.
        data["catboost"] = np.nan

    # The non-selected CatBoost benchmark cannot be estimated from the saved
    # *baseline* artifact. Show unavailable rather than silently fitting a new
    # model on holdout or changing the original development decision.
    evaluated_methods = list(PREDICTIONS) if method == "catboost" else list(BASELINE_METHODS)
    for name in evaluated_methods:
        if data[name].isna().any() or not np.isfinite(data[name].to_numpy()).all():
            raise ValueError(f"Invalid saved-model holdout predictions: {name}")
    data = data.sort_values(["target_week", "sku_id"]).reset_index(drop=True)
    metrics_input = data[["sku_id", "segment", "week_start", "target_week", "target_sales"] + evaluated_methods]
    if method == "catboost":
        error_table = metric_table(metrics_input)
    else:
        # Do not make a fictitious frozen CatBoost prediction when a baseline won.
        def summarize(group: pd.DataFrame) -> dict:
            from stockpilot.forecasting import metrics
            return {name: metrics(group["target_sales"], group[name]) for name in evaluated_methods}
        error_table = {
            "overall": summarize(metrics_input),
            "segments": {name: summarize(group) for name, group in metrics_input.groupby("segment")},
            "origin_weeks": {str(pd.Timestamp(dt).date()): summarize(group)
                             for dt, group in metrics_input.groupby("week_start")},
        }

    radius = float(interval["residual_radius_units"])
    selected_col = data[method]
    intervals = {
        "nominal_coverage": float(interval["nominal_coverage"]),
        "calibrated_radius_units": radius,
        "overall": coverage(data["target_sales"], selected_col, radius),
        "segments": {name: coverage(group["target_sales"], group[method], radius)
                     for name, group in data.groupby("segment", sort=True)},
        "target_weeks": {str(pd.Timestamp(week).date()): coverage(group["target_sales"], group[method], radius)
                         for week, group in data.groupby("target_week", sort=True)},
        "warning": "Measured on frozen historical test; not a future coverage guarantee or latent-demand interval",
    }
    # The reference baseline is chosen on DEVELOPMENT alone, never by looking
    # at holdout outcomes. This comparison remains descriptive, not causal.
    best_dev_baseline = min(BASELINE_METHODS, key=lambda m: dev["overall"][m]["mae"])
    ref = error_table["overall"][best_dev_baseline]["mae"]
    own = error_table["overall"][method]["mae"]
    improvement = round((ref - own) / ref, 6) if ref is not None and ref > 0 else None
    evaluated = set(data["sku_id"])
    segment_population = {}
    for segment, selected in cohort.groupby("segment", sort=True):
        scored = data.loc[data["segment"].eq(segment)]
        segment_population[segment] = {
            "selected_skus": len(selected),
            "scored_skus": scored["sku_id"].nunique(),
            "scored_pairs": len(scored),
            "possible_pairs": len(selected) * config.holdout_weeks,
            "positive_target_rows": int(scored["target_sales"].gt(0).sum()),
            "no_scored_pairs_warning": bool(scored.empty),
        }
    population = {
        "segments": segment_population,
        "frozen_cohort_skus": len(cohort),
        "scored_skus": len(evaluated),
        "scored_pairs": len(data),
        "possible_pairs": len(cohort) * config.holdout_weeks,
        "scored_fraction_of_possible": round(len(data) / (len(cohort) * config.holdout_weeks), 6),
        "target_weeks": config.holdout_weeks,
        "positive_target_rows_by_segment": {
            segment: int(g["target_sales"].gt(0).sum())
            for segment, g in data.groupby("segment", sort=True)
        },
        "excluded_asof_ineligible_pairs": len(cohort) * config.holdout_weeks - len(data),
        "warning": "Evaluation covers as-of eligible frozen SKUs, not all retail SKUs; eligibility can vary by week",
    }
    report = {
        "status": "HOLDOUT_EVALUATED",  # not engineering verified or portfolio ready
        "evaluated_methods": evaluated_methods,
        "selected_method_frozen_on_development": method,
        "dev_selected_reference_baseline": best_dev_baseline,
        "holdout_mae_improvement_vs_dev_chosen_baseline_fraction": improvement,
        "one_step_ahead_each_week_with_observed_prior_weeks": True,
        "not_twelve_week_fixed_origin_forecast": True,
        "model_fit_or_calibration_performed_on_holdout": False,
        "as_of_first": origins[0].date().isoformat(),
        "as_of_last": origins[-1].date().isoformat(),
        "first_target_week": holdout.date().isoformat(),
        "last_target_week": weeks[-1].date().isoformat(),
        "panel_sha256": panel_digest,
        "artifact_metadata_sha256": sha256(metadata_file),
        "model_sha256": model_hash,
        "source": "UCI Online Retail II, observed gross positive sale units, not latent demand",
        "population": population,
        "errors": error_table,
        "intervals": intervals,
        "limitations": [
            "Historic sales are not uncensored demand; stock availability unobserved",
            "Model, cohort, baselines and interval were fixed on development",
            "Later one-step holdout origins may use sales already observed at earlier holdout dates",
            "Inactive as-of SKUs are excluded; intermittent SKU coverage may be weak",
            "Inventory costs and policy impacts are hypothetical simulations only",
        ],
    }
    export = data[["sku_id", "segment", "week_start", "target_week", "target_sales"] + evaluated_methods].copy()
    export["interval_lower"] = np.maximum(0, selected_col.to_numpy() - radius)
    export["interval_upper"] = selected_col.to_numpy() + radius
    export["interval_covered"] = (
        (export["target_sales"] >= export["interval_lower"])
        & (export["target_sales"] <= export["interval_upper"])
    )
    return report, export


def write_holdout(panel_path: Path, reports_dir: Path, artifacts_dir: Path) -> dict:
    report, predictions = evaluate_locked_holdout(
        panel_path=panel_path, reports_dir=reports_dir, artifacts_dir=artifacts_dir
    )
    reports_dir.mkdir(parents=True, exist_ok=True)
    export = predictions.copy()
    for field in ("week_start", "target_week"):
        export[field] = export[field].dt.strftime("%Y-%m-%d")
    export.to_csv(reports_dir / "backtest_holdout.csv", index=False)
    (reports_dir / "holdout_metrics.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    return report
