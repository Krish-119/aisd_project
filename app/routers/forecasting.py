"""
Demand Forecasting Router using XGBoost.
"""

from typing import List, Optional
from datetime import datetime
import pandas as pd
from fastapi import APIRouter, Depends, Query, status, HTTPException
from sqlalchemy.orm import Session

from app.database import get_db
from app.repositories.energy_repository import EnergyRepository
from app.schemas.schemas import ForecastResponse, ForecastPoint, ForecastRunRequest
from ml.forecasting import DemandForecaster

router = APIRouter(prefix="/forecast", tags=["Demand Forecasting"])
forecaster = DemandForecaster()


@router.get("/{zone_id}", response_model=ForecastResponse)
def get_zone_forecast(
    zone_id: str,
    horizon_hours: int = Query(24, ge=1, le=48),
    db: Session = Depends(get_db)
):
    repo = EnergyRepository(db)
    preds = repo.get_latest_predictions(zone_id=zone_id)

    if not preds:
        # Trigger an automatic on-demand run if predictions don't exist yet
        return run_forecast_pipeline(ForecastRunRequest(zone_id=zone_id, horizon_hours=horizon_hours), db)

    points = [
        ForecastPoint(
            timestamp=p.forecast_timestamp.isoformat(),
            predicted_demand_kw=p.predicted_demand_kw,
            lower_bound_kw=p.lower_bound_kw or p.predicted_demand_kw * 0.95,
            upper_bound_kw=p.upper_bound_kw or p.predicted_demand_kw * 1.05,
            horizon_step=idx + 1,
        )
        for idx, p in enumerate(preds[:horizon_hours])
    ]

    return ForecastResponse(
        zone_id=zone_id,
        model_version="xgboost_v1.0",
        forecast_generated_at=preds[0].created_at if preds else datetime.utcnow(),
        horizon_hours=len(points),
        forecasts=points,
    )


@router.post("/run", response_model=ForecastResponse)
def run_forecast_pipeline(
    payload: ForecastRunRequest,
    db: Session = Depends(get_db)
):
    if not forecaster.is_ready:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Forecasting model artifact is not loaded. Train the model first."
        )

    repo = EnergyRepository(db)
    recent_readings = repo.get_recent_history(zone_id=payload.zone_id, limit=168)

    if not recent_readings:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Insufficient historical readings for zone {payload.zone_id} to generate forecasts."
        )

    history_df = pd.DataFrame([
        {"datetime": r.timestamp, "consumption_kw": r.consumption_kw}
        for r in recent_readings
    ])

    forecast_results = forecaster.forecast_next_hours(history_df, horizon_hours=payload.horizon_hours)
    repo.save_predictions(zone_id=payload.zone_id, forecasts=forecast_results, horizon_hours=payload.horizon_hours)

    points = [ForecastPoint(**f) for f in forecast_results]

    return ForecastResponse(
        zone_id=payload.zone_id,
        model_version="xgboost_v1.0",
        forecast_generated_at=datetime.utcnow(),
        horizon_hours=len(points),
        forecasts=points,
    )
