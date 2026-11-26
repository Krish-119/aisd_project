"""
Renewable Energy (Solar PV) Generation Router.
"""

from typing import List, Optional
from datetime import datetime, timedelta
from fastapi import APIRouter, Query

from ml.renewable_forecast import SolarGenerationModel, calculate_net_demand

router = APIRouter(prefix="/renewable", tags=["Renewable Generation"])
solar_model = SolarGenerationModel(peak_capacity_kw=120.0)


@router.get("/forecast")
def get_renewable_forecast(
    horizon_hours: int = Query(24, ge=1, le=48),
    cloud_cover_pct: float = Query(20.0, ge=0.0, le=100.0)
):
    now = datetime.utcnow()
    timestamps = [now + timedelta(hours=i) for i in range(horizon_hours)]
    forecast_points = solar_model.forecast_horizon_kw(timestamps, cloud_cover_pct=cloud_cover_pct)

    total_generation_kwh = sum(p["solar_generation_kw"] for p in forecast_points)
    peak_solar_kw = max((p["solar_generation_kw"] for p in forecast_points), default=0.0)

    return {
        "solar_peak_capacity_kw": solar_model.peak_capacity_kw,
        "horizon_hours": horizon_hours,
        "total_estimated_generation_kwh": round(total_generation_kwh, 2),
        "peak_solar_kw": round(peak_solar_kw, 2),
        "forecasts": forecast_points,
    }
