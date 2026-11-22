"""Holdout evaluation regression tests use a SYNTHETIC panel, never UCI data."""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys

import numpy as np
import pandas as pd
import pytest

from stockpilot.evaluation import coverage, evaluate_locked_holdout, write_holdout
from stockpilot.forecasting import ForecastConfig, write_run
from stockpilot.service import ForecastService
from test_leakage import panel_fixture


@pytest.fixture()
def trained_bundle(tmp_path):
    panel = panel_fixture()
    path = tmp_path / "panel.csv"
    panel.to_csv(path, index=False)
    cfg = ForecastConfig(selection_weeks=32, holdout_weeks=8, high_volume_skus=1,
                         intermittent_skus=1, origin_step_weeks=8, iterations=20)
    reports = tmp_path / "reports"
    artifacts = tmp_path / "artifacts"
    write_run(panel, reports, artifacts, cfg,
              panel_sha256=hashlib.sha256(path.read_bytes()).hexdigest())
    return panel, path, reports, artifacts, cfg


def test_report_scores_frozen_8_weeks_and_serves_independent_coverage(trained_bundle):
    panel, path, reports, artifacts, cfg = trained_bundle
    pre = ForecastService(panel_path=path, reports_dir=reports, artifacts_dir=artifacts)
    assert pre.holdout_coverage is None
    report = write_holdout(path, reports, artifacts)
    assert report["status"] == "HOLDOUT_EVALUATED"
    assert report["population"]["target_weeks"] == 8
    assert report["intervals"]["overall"]["n"] == report["population"]["scored_pairs"]
    assert set(report["errors"]["overall"]) == set(report["evaluated_methods"])
    assert report["first_target_week"] == sorted(panel["week_start"].unique())[-8].strftime("%Y-%m-%d")
    assert not report["model_fit_or_calibration_performed_on_holdout"]
    scores = pd.read_csv(reports / "backtest_holdout.csv")
    assert len(scores) == report["population"]["scored_pairs"]
    assert len(scores) <= cfg.holdout_weeks * 2
    assert (pd.to_datetime(scores["target_week"]) - pd.to_datetime(scores["week_start"])).dt.days.eq(7).all()
    assert scores["interval_covered"].sum() == report["intervals"]["overall"]["covered"]
    after = ForecastService(panel_path=path, reports_dir=reports, artifacts_dir=artifacts)
    forecast = after.forecast("12345", after.cutoff.date().isoformat())
    assert forecast["interval_independent_coverage"] == report["intervals"]["overall"]["realized_coverage"]
    assert forecast["interval_holdout_samples"] == len(scores)
    # Evaluating must not mutate selection/calibration artifacts.
    assert after.metadata == pre.metadata
    assert after.interval == pre.interval


def test_changed_holdout_labels_cannot_change_first_asof_prediction(tmp_path):
    original = panel_fixture()
    altered = original.copy()
    first_holdout = sorted(altered["week_start"].unique())[-8]
    altered.loc[altered["week_start"].ge(first_holdout), "gross_sales_units"] = 99999
    cfg = ForecastConfig(selection_weeks=32, holdout_weeks=8,
                         high_volume_skus=1, intermittent_skus=1, origin_step_weeks=8, iterations=20)
    seen = []
    for key, source in [("a", original), ("b", altered)]:
        root = tmp_path / key
        root.mkdir()
        path = root / "panel.csv"
        source.to_csv(path, index=False)
        write_run(source, root / "reports", root / "artifacts", cfg,
                  panel_sha256=hashlib.sha256(path.read_bytes()).hexdigest())
        report, rows = evaluate_locked_holdout(panel_path=path,
                                               reports_dir=root / "reports", artifacts_dir=root / "artifacts")
        first = rows.loc[rows["target_week"].eq(pd.Timestamp(first_holdout))]
        assert not first.empty
        seen.append((report, first))
    a, b = seen[0][1], seen[1][1]
    # At the pre-holdout as-of cutoff, no changed target may influence any prediction.
    for name in ["baseline_last", "baseline_ma4", "baseline_seasonal"]:
        np.testing.assert_array_equal(a[name], b[name])
    if "catboost" in a:
        np.testing.assert_allclose(a["catboost"], b["catboost"])
    assert not np.array_equal(a["target_sales"], b["target_sales"])
    assert seen[0][0]["model_fit_or_calibration_performed_on_holdout"] is False


def test_stale_model_metadata_is_rejected_and_holdout_read_is_not_trusted(trained_bundle):
    _, path, reports, artifacts, _ = trained_bundle
    write_holdout(path, reports, artifacts)
    data = json.loads((reports / "holdout_metrics.json").read_text())
    data["panel_sha256"] = "x" * 64
    (reports / "holdout_metrics.json").write_text(json.dumps(data))
    svc = ForecastService(panel_path=path, reports_dir=reports, artifacts_dir=artifacts)
    assert svc.holdout_coverage is None
    original = json.loads((artifacts / "metadata.json").read_text())
    original["trained_through_week"] = "1999-01-04"
    (artifacts / "metadata.json").write_text(json.dumps(original))
    with pytest.raises(ValueError, match="Frozen dates"):
        evaluate_locked_holdout(panel_path=path, reports_dir=reports, artifacts_dir=artifacts)


def test_coverage_safely_handles_all_zeros_and_clipped_lower_interval():
    result = coverage(pd.Series([0, 0, 10]), pd.Series([1, 1, 1]), 2)
    assert result["n"] == 3
    assert result["covered"] == 2
    assert result["mean_interval_width_units"] == 3
    with pytest.raises(ValueError, match="finite"):
        coverage(pd.Series([np.nan]), pd.Series([1]), 2)


def test_holdout_cli_generates_evidence(trained_bundle):
    _, path, reports, artifacts, _ = trained_bundle
    root = Path(__file__).resolve().parents[1]
    env = os.environ.copy()
    env["PYTHONPATH"] = str(root / "src")
    p = subprocess.run([
        sys.executable, str(root / "scripts/evaluate.py"), "--split", "holdout",
        "--panel", str(path), "--reports", str(reports), "--artifacts", str(artifacts),
    ], cwd=path.parent, env=env, capture_output=True, text=True)
    assert p.returncode == 0, p.stdout + p.stderr
    assert "Independent holdout report created" in p.stdout
    assert (reports / "backtest_holdout.csv").is_file()


def test_case_study_uses_actual_holdout_and_never_claims_real_savings(trained_bundle):
    _, path, reports, artifacts, _ = trained_bundle
    hold = write_holdout(path, reports, artifacts)
    (reports / "invoice_audit.json").write_text(json.dumps({
        "cutover": {"total_raw_rows": 144},
        "line_kinds": {"return_or_cancellation": 4},
    }))
    (reports / "panel_profile.json").write_text(json.dumps({
        "sku_count": 2, "panel_rows": 144, "assumed_active_zero_sales_weeks": 20,
    }))
    (reports / "simulator_example.json").write_text(json.dumps({
        "sku_id": "12345",
        "baseline_policy": {"hypothetical_costs": {"total": 10}},
        "forecast_policy": {"hypothetical_costs": {"total": 7}},
        "paired_demand_proxy_units": [1] * 8,
        "assumptions": {
            "opening_stock": 100, "lead_time_weeks": 2,
            "holding_cost_per_unit_week": 0.10,
            "shortage_cost_per_unit": 3.0, "fixed_order_cost": 5.0,
        },
    }))
    output = path.parent / "case_study.md"
    root = Path(__file__).resolve().parents[1]
    run = subprocess.run([
        sys.executable, str(root / "scripts/case_study.py"),
        "--reports", str(reports), "--output", str(output),
    ], capture_output=True, text=True)
    assert run.returncode == 0, run.stdout + run.stderr
    text = output.read_text()
    assert hold["first_target_week"] in text
    assert "not measured savings" in text.lower()
    assert "baseline cost **10.00** and selected-policy cost **7.00**" in text
    assert "**8** simulated weeks" in text
    assert "opening stock **100 units**" in text
    assert "hypothetical baseline cost **undefined**" not in text
    assert "not latent" not in text or "not unconstrained demand" in text
    assert "measured independent historical" not in text  # no invented performance label
    # A legacy flat schema should now fail loudly, not silently publish fake numbers.
    (reports / "simulator_example.json").write_text(json.dumps({
        "sku_id": "12345", "baseline_hypothetical_cost": 10,
        "candidate_hypothetical_cost": 7, "paired_demand_weeks": 8,
    }))
    bad = subprocess.run([
        sys.executable, str(root / "scripts/case_study.py"),
        "--reports", str(reports), "--output", str(output),
    ], capture_output=True, text=True)
    assert bad.returncode != 0
    assert "unexpected schema" in bad.stderr
