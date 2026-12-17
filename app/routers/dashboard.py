"""
Consolidated Dashboard Summary Aggregation Router.
"""

import json
from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.database import get_db
from app.repositories.energy_repository import EnergyRepository
from app.schemas.schemas import (
    DashboardSummaryResponse,
    ReadingResponse,
    AnomalyResponse,
    ForecastPoint,
    OptimizationResponse,
    DevicePowerReading,
)
from app.routers.grid import get_grid_status
from app.routers.optimization import get_latest_optimization_result

router = APIRouter(prefix="/dashboard", tags=["Dashboard Aggregation"])


@router.get("/summary", response_model=DashboardSummaryResponse)
def get_dashboard_summary(
    zone_id: str = Query("ZONE_EAST_01"),
    db: Session = Depends(get_db)
):
    repo = EnergyRepository(db)

    # 1. Grid Status
    grid_status = get_grid_status(zone_id=zone_id, db=db)

    # 2. Latest Reading
    latest_reading_orm = repo.get_latest_reading(zone_id)
    latest_reading = ReadingResponse.model_validate(latest_reading_orm) if latest_reading_orm else None

    # 3. Anomalies
    total_anomalies = repo.get_total_anomalies_count(zone_id)
    recent_anomalies_orm = repo.get_anomalies(zone_id=zone_id, limit=5)
    recent_anomalies = [AnomalyResponse.model_validate(a) for a in recent_anomalies_orm]

    # 4. Recent Consumption History (Last 24 readings for chart)
    recent_readings_orm = repo.get_recent_history(zone_id=zone_id, limit=24)
    recent_history = [ReadingResponse.model_validate(r) for r in recent_readings_orm]

    # 5. Upcoming Predictions
    preds_orm = repo.get_latest_predictions(zone_id)
    upcoming_forecasts = [
        ForecastPoint(
            timestamp=p.forecast_timestamp.isoformat(),
            predicted_demand_kw=p.predicted_demand_kw,
            lower_bound_kw=p.lower_bound_kw or p.predicted_demand_kw * 0.95,
            upper_bound_kw=p.upper_bound_kw or p.predicted_demand_kw * 1.05,
            horizon_step=idx + 1,
        )
        for idx, p in enumerate(preds_orm[:24])
    ]

    # 6. Latest Optimization
    opt_result = None
    if not zone_id.startswith("LAB_"):
        try:
            opt_result = get_latest_optimization_result(zone_id=zone_id, db=db)
        except Exception:
            pass

    device_readings = []
    if zone_id.startswith("LAB_"):
        for device in repo.get_zone_devices(zone_id):
            measured = repo.get_latest_reading(device.device_id)
            device_readings.append(DevicePowerReading(
                name=device.name,
                power_w=round(measured.consumption_kw * 1000, 2) if measured else None,
                timestamp=measured.timestamp if measured else None,
                is_simulated=measured.is_simulated if measured else None,
            ))

    return DashboardSummaryResponse(
        zone_id=zone_id,
        grid_status=grid_status,
        latest_reading=latest_reading,
        total_anomalies_detected=total_anomalies,
        recent_anomalies=recent_anomalies,
        recent_consumption_history=recent_history,
        upcoming_forecasts=upcoming_forecasts,
        latest_optimization=opt_result,
        device_readings=device_readings,
    )
