"""
Grid Capacity & Overload Status Router.
"""

from typing import Optional
from datetime import datetime, timezone
from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.database import get_db
from app.repositories.energy_repository import EnergyRepository
from app.services.grid_service import GridCapacityService
from app.schemas.schemas import GridStatusResponse
from ml.renewable_forecast import SolarGenerationModel

router = APIRouter(prefix="/grid", tags=["Grid Capacity & Analysis"])
grid_service = GridCapacityService(default_capacity_kw=600.0)
solar_model = SolarGenerationModel(peak_capacity_kw=120.0)


@router.get("/status", response_model=GridStatusResponse)
def get_grid_status(
    zone_id: str = "ZONE_EAST_01",
    capacity_override: Optional[float] = None,
    db: Session = Depends(get_db)
):
    repo = EnergyRepository(db)
    zone = repo.get_or_create_zone(zone_id)
    capacity = capacity_override if (capacity_override is not None and isinstance(capacity_override, (int, float))) else zone.capacity_kw

    # Latest reading
    latest_reading = repo.get_latest_reading(zone_id)
    current_load_kw = latest_reading.consumption_kw if latest_reading else 320.0

    # Solar generation estimate for right now
    solar_kw = solar_model.estimate_generation_kw(datetime.now(timezone.utc))

    # Forecast peak demand
    preds = repo.get_latest_predictions(zone_id)
    if preds:
        forecast_peak_kw = max(p.predicted_demand_kw for p in preds)
    else:
        forecast_peak_kw = current_load_kw * 1.15

    status_data = grid_service.evaluate_grid_status(
        current_load_kw=current_load_kw,
        forecast_peak_kw=forecast_peak_kw,
        grid_capacity_kw=capacity,
        renewable_generation_kw=solar_kw,
        zone_id=zone_id,
    )
    return GridStatusResponse(**status_data)
