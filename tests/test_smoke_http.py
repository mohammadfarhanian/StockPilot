"""Regression: failed local HTTP responses remain visible and bypass shell proxies."""
from __future__ import annotations

from io import BytesIO
from urllib.error import HTTPError
from urllib.request import ProxyHandler

import importlib.util
from pathlib import Path

spec = importlib.util.spec_from_file_location("stockpilot_smoke_http_test", Path(__file__).resolve().parents[1] / "scripts" / "smoke_http.py")
smoke_http = importlib.util.module_from_spec(spec)
assert spec.loader is not None
spec.loader.exec_module(smoke_http)


class FakeOpener:
    def __init__(self, content: bytes, status: int):
        self.content, self.status = content, status

    def open(self, request, timeout=30):
        if self.status >= 400:
            raise HTTPError(request.full_url, self.status, "error", {}, BytesIO(self.content))
        return FakeResponse(self.content, self.status)


class FakeResponse:
    def __init__(self, content: bytes, status: int):
        self.content, self.status = content, status

    def __enter__(self):
        return self

    def __exit__(self, *_):
        return None

    def read(self):
        return self.content


def test_local_500_plain_text_is_reported_without_json_crash(monkeypatch):
    captured_handlers = []
    def fake_build_opener(*handlers):
        captured_handlers.extend(handlers)
        return FakeOpener(b"Internal Server Error", 500)
    monkeypatch.setattr(smoke_http, "build_opener", fake_build_opener)
    status, data = smoke_http.call("http://127.0.0.1:8766/health")
    assert status == 500
    assert data == {"detail": "Internal Server Error"}
    assert len(captured_handlers) == 1
    assert isinstance(captured_handlers[0], ProxyHandler)
    assert captured_handlers[0].proxies == {}


def test_local_json_http_error_is_preserved(monkeypatch):
    monkeypatch.setattr(smoke_http, "build_opener", lambda *handlers: FakeOpener(b'{"detail":"Not found"}', 404))
    assert smoke_http.call("http://localhost:8766/forecast", {"sku_id": "unknown"}) == (404, {"detail": "Not found"})


def test_valid_http_json_is_preserved(monkeypatch):
    monkeypatch.setattr(smoke_http, "build_opener", lambda *handlers: FakeOpener(b'{"status":"ready"}', 200))
    assert smoke_http.call("http://127.0.0.1:8766/health") == (200, {"status": "ready"})


def test_success_status_without_required_body_does_not_pass_contract():
    assert not smoke_http.response_is_valid("health", 200, 200, {}, "12345", "2011-09-05")
    assert not smoke_http.response_is_valid("valid_forecast", 200, 200, {}, "12345", "2011-09-05")
    assert not smoke_http.response_is_valid("valid_simulation", 200, 200, {}, "12345", "2011-09-05")


def test_live_forecast_response_contract():
    good = {
        "sku_id": "12345", "as_of_week": "2011-09-05", "horizon_weeks": 1,
        "target_week": "2011-09-12", "target": "observed gross sales units",
        "selected_forecast_units": 24.0,
    }
    assert smoke_http.response_is_valid("valid_forecast", 200, 200, good, "12345", "2011-09-05")
    assert not smoke_http.response_is_valid("valid_forecast", 200, 200, {**good, "selected_forecast_units": -1}, "12345", "2011-09-05")
    assert not smoke_http.response_is_valid("valid_forecast", 200, 200, {**good, "sku_id": "other"}, "12345", "2011-09-05")


def test_simulation_requires_matching_paired_demand_path_and_warning():
    pair = {
        "trajectory": [{"demand_proxy_units": x} for x in (1, 2, 3, 4)],
        "hypothetical_costs": {"total": 8.5},
    }
    good = {
        "paired_demand_proxy_units": [1, 2, 3, 4],
        "baseline_policy": pair, "forecast_policy": pair,
        "disclaimer": "SIMULATION ONLY: hypothetical inventory",
    }
    assert smoke_http.response_is_valid("valid_simulation", 200, 200, good, "12345", "2011-09-05")
    bad_policy = {"trajectory": [{"demand_proxy_units": 9}] * 4, "hypothetical_costs": {"total": 8.5}}
    assert not smoke_http.response_is_valid("valid_simulation", 200, 200, {**good, "forecast_policy": bad_policy}, "12345", "2011-09-05")
    assert not smoke_http.response_is_valid("valid_simulation", 200, 200, {**good, "disclaimer": "real savings"}, "12345", "2011-09-05")
