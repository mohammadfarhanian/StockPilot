"""Thin local FastAPI wrapper over the single saved ForecastService."""

from __future__ import annotations

from datetime import date
from pathlib import Path

from fastapi import Depends, FastAPI, HTTPException, Request
from pydantic import BaseModel, Field

from stockpilot.inventory import Scenario, MAX_SCENARIO_STOCK, MAX_SCENARIO_COST
from stockpilot.service import ForecastService, UnknownSKU, UnsupportedForecast


class ForecastRequest(BaseModel):
    sku_id: str = Field(min_length=1)
    as_of_week: date
    horizon_weeks: int = Field(default=1, ge=1, le=1)


class ScenarioRequest(ForecastRequest):
    opening_stock: int = Field(default=100, ge=0, le=MAX_SCENARIO_STOCK)
    lead_time_weeks: int = Field(default=2, ge=1, le=12)
    weeks: int = Field(default=8, ge=2, le=12)
    holding_cost_per_unit_week: float = Field(default=0.10, ge=0, le=MAX_SCENARIO_COST, allow_inf_nan=False)
    shortage_cost_per_unit: float = Field(default=3.0, ge=0, le=MAX_SCENARIO_COST, allow_inf_nan=False)
    fixed_order_cost: float = Field(default=5.0, ge=0, le=MAX_SCENARIO_COST, allow_inf_nan=False)
    seed: int = Field(default=27, ge=0, le=2**32 - 1)

    def to_scenario(self) -> Scenario:
        return Scenario(**self.model_dump(exclude={"sku_id", "as_of_week", "horizon_weeks"}))


def create_app(service: ForecastService | None = None) -> FastAPI:
    api = FastAPI(title="StockPilot: observed-sales forecasts and hypothetical inventory", version="0.4.0")
    api.state.forecast_service = service

    def load(request: Request) -> ForecastService:
        if request.app.state.forecast_service is None:
            try:
                request.app.state.forecast_service = ForecastService(
                    panel_path=Path("data/processed/sku_week_panel.csv"),
                    reports_dir=Path("reports"), artifacts_dir=Path("artifacts"),
                )
            except (OSError, ValueError, KeyError) as exc:
                raise HTTPException(status_code=503, detail=f"Trained artifacts unavailable: {exc}") from exc
        return request.app.state.forecast_service

    @api.get("/health")
    def health(request: Request) -> dict:
        try:
            svc = load(request)
        except HTTPException as exc:
            raise HTTPException(status_code=503, detail=exc.detail) from exc
        return {"status": "ready", **svc.overview()}

    @api.post("/forecast")
    def forecast(body: ForecastRequest, svc: ForecastService = Depends(load)) -> dict:
        try:
            return svc.forecast(body.sku_id, body.as_of_week.isoformat(), body.horizon_weeks)
        except UnknownSKU as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except UnsupportedForecast as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc

    @api.post("/inventory-scenario")
    def inventory_scenario(body: ScenarioRequest, svc: ForecastService = Depends(load)) -> dict:
        try:
            return svc.scenario(body.sku_id, body.as_of_week.isoformat(), body.to_scenario(), body.horizon_weeks)
        except UnknownSKU as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except UnsupportedForecast as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc

    return api


app = create_app()
