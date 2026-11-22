from __future__ import annotations

import json

import pandas as pd
import pytest

from stockpilot.forecasting import (
    ForecastConfig, choose_method, calibrate_interval,
    metrics, write_run,
)
from test_leakage import panel_fixture


def test_undefined_zero_wape_has_reason_not_zero():
    report = metrics([0, 0], [0, 2])
    assert report["mae"] == 1
    assert report["wape"] is None
    assert "undefined" in report["wape_note"]
    assert report["bias"] == 1


def test_baseline_tie_prefers_simple_and_interval_coverage_is_labelled():
    df = pd.DataFrame({
        "target_sales": [0, 2, 4],
        "baseline_last": [0, 2, 4],
        "baseline_ma4": [0, 2, 4],
        "baseline_seasonal": [3, 3, 3],
        "catboost": [1, 1, 1],
        "segment": ["intermittent", "high_volume", "high_volume"],
    })
    assert choose_method(df) == "baseline_last"
    q = calibrate_interval(df, "baseline_last")
    assert q["residual_radius_units"] == 0
    assert q["holdout_coverage"] is None
    assert q["realized_development_coverage_optimistic"] == 1


def test_real_rolling_pipeline_invariant_to_all_holdout_values(tmp_path):
    cfg = ForecastConfig(selection_weeks=32, holdout_weeks=8,
        high_volume_skus=1, intermittent_skus=1, origin_step_weeks=8, iterations=20)
    original = panel_fixture()
    first_holdout = sorted(original["week_start"].unique())[-cfg.holdout_weeks]
    result = write_run(original, tmp_path / "r1", tmp_path / "m1", cfg)
    changed = original.copy()
    changed.loc[changed["week_start"].ge(first_holdout), "gross_sales_units"] = 999999
    result2 = write_run(changed, tmp_path / "r2", tmp_path / "m2", cfg)
    assert result == result2
    for name in ("backtest_dev.csv", "forecast_metrics_dev.json", "interval_checks.json", "frozen_cohort.csv"):
        assert (tmp_path / "r1" / name).read_bytes() == (tmp_path / "r2" / name).read_bytes()
    split = json.loads((tmp_path / "r1/split_manifest.json").read_text())
    assert split["full_holdout_has_not_been_scored"]
    assert split["first_holdout_week"] == pd.Timestamp(first_holdout).date().isoformat()
    preds = pd.read_csv(tmp_path / "r1/backtest_dev.csv")
    assert (pd.to_datetime(preds["target_week"]) < first_holdout).all()
    assert preds[["baseline_last", "baseline_ma4", "baseline_seasonal", "catboost"]].notna().all().all()
    assert set(preds["segment"]) == {"high_volume", "intermittent"}
    assert json.loads((tmp_path / "m1/metadata.json").read_text())["trained_through_week"] < split["first_holdout_week"]


def test_invalid_cohort_fails_instead_of_silently_relaxing():
    from stockpilot.forecasting import freeze_cohort
    df = panel_fixture()
    cfg = ForecastConfig(selection_weeks=32, holdout_weeks=8, high_volume_skus=100, intermittent_skus=1)
    with pytest.raises(ValueError, match="Not enough high-volume"):
        freeze_cohort(df, df["week_start"].min() + pd.DateOffset(weeks=31), cfg)


def test_catboost_native_artifact_save_reload_parity(tmp_path):
    from stockpilot.forecasting import fit_frozen_artifact, freeze_cohort, timeline
    cfg = ForecastConfig(selection_weeks=32, holdout_weeks=8,
        high_volume_skus=1, intermittent_skus=1, iterations=20)
    panel = panel_fixture()
    _, selection, holdout = timeline(panel, cfg)
    dev = panel.loc[panel["week_start"].lt(holdout)]
    cohort = freeze_cohort(dev, selection, cfg)
    metadata = fit_frozen_artifact(dev, cohort, dev["week_start"].max(), cfg, "catboost", tmp_path)
    assert metadata["model_parity_verified_on_samples"] == 10
    assert (tmp_path / "model.cbm").stat().st_size > 0
    assert metadata["eligible_skus_at_cutoff"] == ["12345", "54321"]
