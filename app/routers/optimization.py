"""
PuLP Constrained Load Optimization Router.
"""

from typing import Optional
import json
from fastapi import APIRouter, Depends, Query, status, HTTPException
from sqlalchemy.orm import Session

from app.database import get_db
from app.repositories.energy_repository import EnergyRepository
from app.schemas.schemas import OptimizationRunRequest, OptimizationResponse
from optimization.load_optimizer import LoadOptimizer

router = APIRouter(prefix="/optimization", tags=["Load Optimization"])
optimizer = LoadOptimizer()


@router.post("/run", response_model=OptimizationResponse)
def run_optimization(
    payload: OptimizationRunRequest,
    db: Session = Depends(get_db)
):
    repo = EnergyRepository(db)
    zone = repo.get_or_create_zone(payload.zone_id)
    capacity = payload.grid_capacity_kw or zone.capacity_kw

    # Retrieve forecast curve for the next 24 hours
    preds = repo.get_latest_predictions(payload.zone_id)
    if preds and len(preds) >= 12:
        baseline_forecast = [p.predicted_demand_kw for p in preds[:payload.horizon_hours]]
    else:
        # Fallback baseline curve from recent readings or typical diurnal profile
        baseline_forecast = [
            260, 250, 245, 240, 245, 260, 285, 320, 340, 350, 360, 365,
            370, 365, 360, 375, 390, 410, 400, 380, 360, 330, 300, 275
        ][:payload.horizon_hours]

    # Retrieve configured load devices
    devices_orm = repo.get_zone_devices(payload.zone_id)
    if devices_orm:
        devices = [
            {
                "id": d.device_id,
                "name": d.name,
                "is_flexible": d.is_flexible,
                "power_kw": d.power_kw,
                "duration_hours": d.duration_hours,
                "required_kwh": d.required_kwh,
                "start_hour": d.start_hour,
                "deadline_hour": d.deadline_hour,
                "priority": d.priority,
            }
            for d in devices_orm
        ]
    else:
        devices = optimizer.get_default_devices()

    # Solve optimization problem
    result = optimizer.optimize_schedule(
        baseline_forecast_kw=baseline_forecast,
        devices=devices,
        grid_capacity_kw=capacity,
    )

    # Persist results in database
    repo.save_optimization_result(
        zone_id=payload.zone_id,
        res=result,
        raw_json=json.dumps(result),
    )

    return OptimizationResponse(**result)


@router.get("/results", response_model=Optional[OptimizationResponse])
def get_latest_optimization_result(
    zone_id: str = "ZONE_EAST_01",
    db: Session = Depends(get_db)
):
    repo = EnergyRepository(db)
    res_orm = repo.get_latest_optimization(zone_id)
    if not res_orm or not res_orm.raw_result_json:
        # Run a default optimization if none exists yet
        return run_optimization(OptimizationRunRequest(zone_id=zone_id), db)

    parsed = json.loads(res_orm.raw_result_json)
    return OptimizationResponse(**parsed)
