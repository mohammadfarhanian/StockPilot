"""Frozen-cohort rolling-origin comparison against one CatBoost candidate.

This module never reads the *values* of the final date holdout. The caller
passes the panel truncated strictly before the holdout start. This is a
selection and calibration stage, NOT independent test-set verification.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
from pathlib import Path
import json

from catboost import CatBoostRegressor
import numpy as np
import pandas as pd

from stockpilot.features import MODEL_FEATURES, make_asof_features

PREDICTIONS = ["baseline_last", "baseline_ma4", "baseline_seasonal", "catboost"]


@dataclass(frozen=True)
class ForecastConfig:
    selection_weeks: int = 52
    holdout_weeks: int = 12
    high_volume_skus: int = 24
    intermittent_skus: int = 6
    origin_step_weeks: int = 4
    iterations: int = 160
    random_seed: int = 27

    def validate(self) -> None:
        if self.selection_weeks < 16 or self.holdout_weeks < 2:
            raise ValueError("Selection needs >=16 weeks, holdout >=2 weeks")
        if self.high_volume_skus < 1 or self.intermittent_skus < 1:
            raise ValueError("Choose >=1 high and >=1 intermittent SKU")
        if self.origin_step_weeks < 1 or self.iterations < 10:
            raise ValueError("origin step must be >=1 and iterations >=10")


def timeline(panel: pd.DataFrame, config: ForecastConfig) -> tuple[pd.DatetimeIndex, pd.Timestamp, pd.Timestamp]:
    """Return complete source calendar, fixed selection cutoff, holdout start."""
    config.validate()
    weeks = pd.DatetimeIndex(sorted(pd.to_datetime(panel["week_start"].unique())))
    if len(weeks) <= config.selection_weeks + config.holdout_weeks + 3:
        raise ValueError("Not enough weeks for selection, development and holdout")
    if not weeks.to_series().diff().dropna().dt.days.eq(7).all():
        raise ValueError("Global weekly calendar has gaps")
    selection_cutoff = weeks[config.selection_weeks - 1]
    holdout_start = weeks[-config.holdout_weeks]
    return weeks, selection_cutoff, holdout_start


def freeze_cohort(
    development_panel: pd.DataFrame, selection_cutoff: pd.Timestamp, config: ForecastConfig
) -> pd.DataFrame:
    """Choose exactly 24 volume and 6 intermittently-selling SKUs by past activity.

    Only weeks <= selection_cutoff are permitted. Sorting is deterministic; if
    there are insufficient eligible SKUs, fail rather than silently relaxing
    cohort eligibility or choosing from model test performance.
    """
    prior = development_panel.loc[development_panel["week_start"].le(selection_cutoff)].copy()
    if prior.empty or prior["week_start"].max() != selection_cutoff:
        raise ValueError("Selection cutoff has no prior panel")
    prior["sku_id"] = prior["sku_id"].astype(str)
    prior["active_flag"] = prior["active_flag"].astype(bool)
    records = []
    for sku, group in prior.groupby("sku_id", sort=True):
        current = group.loc[group["week_start"].eq(selection_cutoff)]
        if len(current) != 1 or not bool(current["active_flag"].iloc[0]):
            continue
        active = group.loc[group["active_flag"]]
        positives = int(active["gross_sales_units"].gt(0).sum())
        active_count = len(active)
        if active_count < 12 or positives < 4:
            continue
        records.append({
            "sku_id": sku,
            "selection_gross_units": int(active["gross_sales_units"].sum()),
            "selection_active_weeks": active_count,
            "selection_positive_weeks": positives,
            "selection_active_zero_ratio": round(1 - positives / active_count, 6),
        })
    source = pd.DataFrame.from_records(records)
    if source.empty:
        raise ValueError("No selection-window SKU passed activity and history criteria")
    volume_candidates = source.loc[source["selection_positive_weeks"].ge(8)].sort_values(
        ["selection_gross_units", "sku_id"], ascending=[False, True]
    )
    volume = volume_candidates.head(config.high_volume_skus).copy()
    if len(volume) != config.high_volume_skus:
        raise ValueError("Not enough high-volume SKUs under frozen selection rules")
    others = source.loc[~source["sku_id"].isin(volume["sku_id"])]
    intermittent_candidates = others.loc[
        others["selection_active_zero_ratio"].ge(0.35)
    ].sort_values(
        ["selection_active_zero_ratio", "selection_gross_units", "sku_id"],
        ascending=[False, False, True],
    )
    intermittent = intermittent_candidates.head(config.intermittent_skus).copy()
    if len(intermittent) != config.intermittent_skus:
        raise ValueError("Not enough intermittent SKUs under frozen selection rules")
    volume["segment"] = "high_volume"
    intermittent["segment"] = "intermittent"
    return pd.concat([volume, intermittent], ignore_index=True)


def make_model(config: ForecastConfig) -> CatBoostRegressor:
    return CatBoostRegressor(
        loss_function="MAE", iterations=config.iterations, depth=5,
        learning_rate=0.045, l2_leaf_reg=5,
        random_seed=config.random_seed, thread_count=2,
        cat_features=["sku_id"], verbose=False, allow_writing_files=False,
    )


def candidates(features: pd.DataFrame, cohort: pd.DataFrame) -> pd.DataFrame:
    data = features.loc[features["sku_id"].isin(cohort["sku_id"])].copy()
    data = data.merge(cohort[["sku_id", "segment"]], on="sku_id", validate="many_to_one")
    data = data.loc[data["eligible_asof"] & data["target_sales"].notna()].copy()
    data = data.loc[data[MODEL_FEATURES].notna().all(axis=1)].copy()
    return data


def baseline_predictions(data: pd.DataFrame) -> pd.DataFrame:
    result = data.copy()
    result["baseline_last"] = result["lag_1"].astype(float)
    result["baseline_ma4"] = result["mean_4"].astype(float)
    result["baseline_seasonal"] = result["seasonal_52"].fillna(result["mean_4"]).astype(float)
    result["seasonal_fallback"] = result["seasonal_52"].isna()
    return result


def origin_weeks(weeks: pd.DatetimeIndex, config: ForecastConfig) -> list[pd.Timestamp]:
    holdout_idx = len(weeks) - config.holdout_weeks
    # Do not let the last development target fall on the first holdout week.
    last_dev_origin_idx = holdout_idx - 2
    first_dev_origin_idx = config.selection_weeks
    origins = list(range(first_dev_origin_idx, last_dev_origin_idx + 1, config.origin_step_weeks))
    if origins and origins[-1] != last_dev_origin_idx:
        origins.append(last_dev_origin_idx)
    if not origins:
        raise ValueError("No development forecast origins")
    return [pd.Timestamp(weeks[index]) for index in origins]


def rolling_development(
    development_panel: pd.DataFrame,
    cohort: pd.DataFrame,
    origins: list[pd.Timestamp],
    config: ForecastConfig,
) -> tuple[pd.DataFrame, list[dict]]:
    features = make_asof_features(development_panel)
    data = baseline_predictions(candidates(features, cohort))
    forecasts: list[pd.DataFrame] = []
    skipped: list[dict] = []
    for origin in origins:
        train = data.loc[data["week_start"].lt(origin)]
        test = data.loc[data["week_start"].eq(origin)]
        if test.empty:
            skipped.append({"as_of_week": origin.date().isoformat(), "reason": "no active eligible SKUs"})
            continue
        if len(train) < 20:
            raise ValueError(f"Only {len(train)} training samples before {origin.date()}")
        # The training label of an as-of week < origin is known by the end of origin.
        if not train["target_week"].le(origin).all():
            raise AssertionError("Target after forecast origin leaked into fitting")
        model = make_model(config)
        model.fit(train[MODEL_FEATURES], train["target_sales"])
        preds = np.maximum(0, model.predict(test[MODEL_FEATURES]).astype(float))
        frame = test[[
            "sku_id", "segment", "week_start", "target_week", "target_sales",
            "baseline_last", "baseline_ma4", "baseline_seasonal", "seasonal_fallback",
        ]].copy()
        frame["catboost"] = preds
        forecasts.append(frame)
    if not forecasts:
        raise ValueError("No development prediction samples; frozen cohort may be inactive")
    results = pd.concat(forecasts, ignore_index=True)
    if results[["sku_id", "target_week"]].duplicated().any():
        raise AssertionError("Repeated SKU/target-week predictions across origins")
    if results[PREDICTIONS + ["target_sales"]].isna().any().any():
        raise AssertionError("Missing predictions or observed outcomes")
    return results.sort_values(["week_start", "sku_id"]).reset_index(drop=True), skipped


def metrics(actual: pd.Series | np.ndarray, predicted: pd.Series | np.ndarray) -> dict:
    a = np.asarray(actual, dtype=float)
    p = np.asarray(predicted, dtype=float)
    if len(a) == 0:
        return {"n": 0, "mae": None, "wape": None, "bias": None, "wape_note": "no samples"}
    if not np.isfinite(a).all() or not np.isfinite(p).all():
        raise ValueError("Nonfinite error calculation input")
    abs_error = np.abs(a - p)
    denom = float(np.abs(a).sum())
    return {
        "n": len(a),
        "mae": round(float(abs_error.mean()), 6),
        "wape": round(float(abs_error.sum() / denom), 6) if denom > 0 else None,
        "bias": round(float((p - a).mean()), 6),
        "wape_note": None if denom > 0 else "undefined: zero observed-sales denominator",
    }


def metric_table(results: pd.DataFrame) -> dict:
    def summarize(group: pd.DataFrame) -> dict:
        return {name: metrics(group["target_sales"], group[name]) for name in PREDICTIONS}

    return {
        "overall": summarize(results),
        "segments": {name: summarize(g) for name, g in results.groupby("segment", sort=True)},
        "origin_weeks": {
            str(pd.Timestamp(date).date()): summarize(g)
            for date, g in results.groupby("week_start", sort=True)
        },
        "meaning": "1-week-ahead observed-sales error, not latent demand or real inventory impact",
    }


def choose_method(results: pd.DataFrame) -> str:
    """Lowest pooled development MAE. Tie order favors simpler baselines."""
    scores = {name: metrics(results["target_sales"], results[name])["mae"] for name in PREDICTIONS}
    return min(PREDICTIONS, key=lambda name: (scores[name], PREDICTIONS.index(name)))


def calibrate_interval(results: pd.DataFrame, chosen_method: str, coverage: float = 0.90) -> dict:
    """Absolute-residual interval from dev data only; no finite-sample guarantee.

    Reporting coverage on the *same* folds used to choose/calibrate the method
    is optimistic. True out-of-sample coverage must be measured in M3 holdout.
    """
    if chosen_method not in PREDICTIONS or not 0 < coverage < 1:
        raise ValueError("Bad method or requested nominal coverage")
    residuals = np.abs(results["target_sales"].to_numpy() - results[chosen_method].to_numpy())
    radius = float(np.quantile(residuals, coverage, method="higher"))
    prediction = results[chosen_method].to_numpy()
    lower = np.maximum(0, prediction - radius)
    upper = prediction + radius
    actual = results["target_sales"].to_numpy()
    covered = (actual >= lower) & (actual <= upper)
    return {
        "calibration_source": "development rolling-origin errors only; method chosen on the same folds",
        "chosen_method": chosen_method,
        "nominal_coverage": coverage,
        "residual_radius_units": radius,
        "calibration_samples": len(results),
        "realized_development_coverage_optimistic": round(float(covered.mean()), 6),
        "mean_development_interval_width_units": round(float((upper - lower).mean()), 6),
        "development_segment_coverage_optimistic": {
            name: round(float(covered[group.index.to_numpy()].mean()), 6)
            for name, group in results.reset_index(drop=True).groupby("segment", sort=True)
        },
        "holdout_coverage": None,
        "warning": "Empirical symmetric residual interval; no proven latent-demand or distribution-free coverage",
    }


def fit_frozen_artifact(
    development_panel: pd.DataFrame,
    cohort: pd.DataFrame,
    cutoff: pd.Timestamp,
    config: ForecastConfig,
    chosen_method: str,
    destination: Path,
) -> dict:
    """Save selected pre-holdout forecast state, never train with holdout labels."""
    destination.mkdir(parents=True, exist_ok=True)
    raw_features = make_asof_features(development_panel)
    asof_data = baseline_predictions(candidates(raw_features, cohort))
    train = asof_data.loc[asof_data["week_start"].lt(cutoff)]
    if not train["target_week"].le(cutoff).all():
        raise AssertionError("Artifact fitting would use future target")
    if train.empty:
        raise ValueError("No training examples for pre-holdout artifact")
    # At the final development cutoff, the next-week label must be unknown.
    # Create prediction eligibility without requiring target_sales to exist.
    prediction_rows = raw_features.loc[
        raw_features["week_start"].eq(cutoff)
        & raw_features["eligible_asof"]
        & raw_features["sku_id"].isin(cohort["sku_id"])
        & raw_features[MODEL_FEATURES].notna().all(axis=1)
    ]
    saved = {
        "method": chosen_method,
        "trained_through_week": cutoff.date().isoformat(),
        "next_target_week": (cutoff + pd.DateOffset(weeks=1)).date().isoformat(),
        "training_examples": len(train),
        "eligible_skus_at_cutoff": sorted(prediction_rows["sku_id"].tolist()),
        "forecast_target": "gross observed sales units",
        "features": MODEL_FEATURES,
        "config": asdict(config),
        "cohort_skus": sorted(cohort["sku_id"].tolist()),
        "hypothetical_inventory_only": True,
    }
    model_file = destination / "model.cbm"
    if chosen_method == "catboost":
        model = make_model(config)
        model.fit(train[MODEL_FEATURES], train["target_sales"])
        model.save_model(str(model_file))
        reloaded = CatBoostRegressor()
        reloaded.load_model(str(model_file))
        sample = train[MODEL_FEATURES].head(10)
        if not np.allclose(model.predict(sample), reloaded.predict(sample), atol=1e-8):
            raise AssertionError("CatBoost model save/load changed predictions")
        saved["model_artifact"] = str(model_file)
        saved["model_parity_verified_on_samples"] = len(sample)
    else:
        model_file.unlink(missing_ok=True)
        saved["model_artifact"] = None
        saved["model_parity_verified_on_samples"] = None
    (destination / "metadata.json").write_text(json.dumps(saved, indent=2) + "\n")
    return saved


def write_run(
    full_panel: pd.DataFrame,
    report_dir: Path,
    artifact_dir: Path,
    config: ForecastConfig,
    panel_sha256: str | None = None,
) -> dict:
    """Execute M1 with hard separation of calendar holdout before model calls."""
    weeks, selection, holdout = timeline(full_panel, config)
    panel = full_panel.copy()
    panel["week_start"] = pd.to_datetime(panel["week_start"])
    dev = panel.loc[panel["week_start"].lt(holdout)].copy()
    # No fitting/selection/calibration function receives any holdout value.
    cohort = freeze_cohort(dev, selection, config)
    origins = origin_weeks(weeks, config)
    predictions, skipped = rolling_development(dev, cohort, origins, config)
    if not predictions["target_week"].lt(holdout).all():
        raise AssertionError("Development predictions included holdout target")
    chosen = choose_method(predictions)
    table = metric_table(predictions)
    intervals = calibrate_interval(predictions, chosen)
    report_dir.mkdir(parents=True, exist_ok=True)
    cohort.to_csv(report_dir / "frozen_cohort.csv", index=False)
    export = predictions.copy()
    for column in ["week_start", "target_week"]:
        export[column] = export[column].dt.strftime("%Y-%m-%d")
    export.to_csv(report_dir / "backtest_dev.csv", index=False)
    end_dev = weeks[-config.holdout_weeks - 1]
    metadata = fit_frozen_artifact(dev, cohort, end_dev, config, chosen, artifact_dir)
    metadata["input_panel_sha256"] = panel_sha256
    (artifact_dir / "metadata.json").write_text(json.dumps(metadata, indent=2) + "\n")
    split = {
        "selection_cutoff": selection.date().isoformat(),
        "last_development_week": end_dev.date().isoformat(),
        "first_holdout_week": holdout.date().isoformat(),
        "last_holdout_week": weeks[-1].date().isoformat(),
        "holdout_weeks": config.holdout_weeks,
        "origin_weeks": [date.date().isoformat() for date in origins],
        "skipped_origins": skipped,
        "cohort_skipped_inactive_not_scored": True,
        "candidate_rows": len(predictions),
        "cohort_size": len(cohort),
        "cohort_selection_uses_only_weeks_lte": selection.date().isoformat(),
        "calibration_uses_only_development": True,
        "full_holdout_has_not_been_scored": True,
        "inactive_target_week_not_filtered": True,
        "config": asdict(config),
        "input_panel_sha256": panel_sha256,
    }
    (report_dir / "split_manifest.json").write_text(json.dumps(split, indent=2) + "\n")
    table["selected_method"] = chosen
    table["evaluation_design"] = "matching origin/SKU pairs for all baseline and CatBoost candidates"
    (report_dir / "forecast_metrics_dev.json").write_text(json.dumps(table, indent=2) + "\n")
    (report_dir / "interval_checks.json").write_text(json.dumps(intervals, indent=2) + "\n")
    # Exactly how much of each frozen segment remains forecastable over time.
    # Do not call intermittent cohort performance proven if it has only zeros.
    population = {}
    eligible_at_final = set(metadata["eligible_skus_at_cutoff"])
    for segment, selected in cohort.groupby("segment", sort=True):
        evaluated = predictions.loc[predictions["segment"].eq(segment)]
        population[segment] = {
            "selected_skus": len(selected),
            "selected_sku_ids": sorted(selected["sku_id"].tolist()),
            "possible_origin_sku_pairs": len(selected) * len(origins),
            "scored_origin_sku_pairs": len(evaluated),
            "positive_observed_target_rows": int(evaluated["target_sales"].gt(0).sum()),
            "zero_observed_target_rows": int(evaluated["target_sales"].eq(0).sum()),
            "eligible_at_saved_cutoff": len(set(selected["sku_id"]) & eligible_at_final),
            "no_positive_dev_targets_warning": bool(len(evaluated) and not evaluated["target_sales"].gt(0).any()),
        }
    (report_dir / "evaluation_population_audit.json").write_text(json.dumps({
        "segments": population,
        "selection_is_frozen_on_first_calendar_window": True,
        "eligibility_uses_asof_activity_only": True,
        "holdout_not_inspected": True,
        "caution": "Low scored counts or all-zero target rows do not demonstrate intermittent-demand forecasting skill",
    }, indent=2) + "\n")
    (report_dir / "artifact_metadata.json").write_text(json.dumps(metadata, indent=2) + "\n")
    return {"selected_method": chosen, "dev_rows": len(predictions),
            "cohort_count": len(cohort), "origins_used": predictions["week_start"].nunique(),
            "first_holdout_week": holdout.date().isoformat(),
            "dev_mae": table["overall"][chosen]["mae"],
            "interval_radius": intervals["residual_radius_units"]}
