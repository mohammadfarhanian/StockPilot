"""Real model-backed endpoint tests on a clearly synthetic weekly panel."""
from __future__ import annotations

import hashlib
from pathlib import Path

from fastapi.testclient import TestClient
import pytest

from stockpilot.api import create_app
from stockpilot.inventory import Scenario
from stockpilot.forecasting import ForecastConfig, write_run
from stockpilot.service import ForecastService, UnsupportedForecast
from test_leakage import panel_fixture


@pytest.fixture(scope="module")
def fixture_bundle(tmp_path_factory):
    tmp = tmp_path_factory.mktemp("service_fixture")
    panel = panel_fixture()
    path = tmp / "panel.csv"
    panel.to_csv(path, index=False)
    config = ForecastConfig(selection_weeks=32, holdout_weeks=8, high_volume_skus=1,
        intermittent_skus=1, origin_step_weeks=8, iterations=20)
    write_run(panel, tmp / "reports", tmp / "artifacts", config,
              panel_sha256=hashlib.sha256(path.read_bytes()).hexdigest())
    svc = ForecastService(panel_path=path, reports_dir=tmp / "reports", artifacts_dir=tmp / "artifacts")
    return svc, path, tmp


def test_shared_service_really_loads_and_forecasts(fixture_bundle):
    svc, _, _ = fixture_bundle
    as_of = svc.cutoff.date().isoformat()
    result = svc.forecast("12345", as_of)
    assert result["interval_independent_coverage"] is None
    assert result["selected_forecast_units"] >= 0
    assert result["target_week"] > as_of
    assert max(svc.panel_asof["week_start"]) == svc.cutoff
    api = create_app(svc)
    with TestClient(api) as client:
        assert client.get("/health").json()["status"] == "ready"
        body = {"sku_id": "12345", "as_of_week": as_of, "horizon_weeks": 1}
        resp = client.post("/forecast", json=body)
        assert resp.status_code == 200
        assert resp.json() == result
        scenario_body = {**body, "weeks": 4, "opening_stock": 5, "lead_time_weeks": 2}
        scenario = client.post("/inventory-scenario", json=scenario_body)
        assert scenario.status_code == 200
        assert scenario.json() == svc.scenario("12345", as_of, Scenario(opening_stock=5, lead_time_weeks=2, weeks=4))


def test_errors_and_out_of_scope_rejected(fixture_bundle):
    svc, _, _ = fixture_bundle
    with TestClient(create_app(svc)) as client:
        asof = svc.cutoff.date().isoformat()
        common = {"sku_id": "12345", "as_of_week": asof}
        assert client.post("/forecast", json={**common, "horizon_weeks": 4}).status_code == 422
        assert client.post("/forecast", json={"sku_id": "not-in-cohort", "as_of_week": asof}).status_code == 404
        assert client.post("/forecast", json={**common, "as_of_week": "2020-01-06"}).status_code == 422
        assert client.post("/inventory-scenario", json={**common, "opening_stock": -1}).status_code == 422
        assert client.post("/inventory-scenario", json={**common, "shortage_cost_per_unit": -1}).status_code == 422
        assert client.post("/inventory-scenario", json={**common, "lead_time_weeks": 0}).status_code == 422
        assert client.post("/inventory-scenario", json={**common, "fixed_order_cost": "Infinity"}).status_code == 422
        assert client.post("/inventory-scenario", json={**common, "holding_cost_per_unit_week": 1e308}).status_code == 422
        assert client.post("/inventory-scenario", json={**common, "opening_stock": 1_000_001}).status_code == 422


def test_modified_panel_fails_artifact_checksum(fixture_bundle):
    svc, panel_path, tmp = fixture_bundle
    modified = tmp / "modified.csv"
    data = panel_path.read_text()
    modified.write_text(data.replace(",4,True", ",999,True", 1))
    with pytest.raises(ValueError, match="checksum"):
        ForecastService(panel_path=modified, reports_dir=tmp / "reports", artifacts_dir=tmp / "artifacts")


def test_ineligible_sku_rejected(fixture_bundle):
    svc, _, _ = fixture_bundle
    # Explicitly exercise the activity gate, not an invented stockout inference.
    previously = set(svc.eligible_skus)
    try:
        svc.eligible_skus.discard("54321")
        with pytest.raises(UnsupportedForecast, match="inactive"):
            svc.forecast("54321", svc.cutoff.date().isoformat())
    finally:
        svc.eligible_skus.clear()
        svc.eligible_skus.update(previously)
