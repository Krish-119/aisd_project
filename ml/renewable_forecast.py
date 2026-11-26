"""
Renewable Energy Forecasting & Net Grid Demand module.
Estimates solar photovoltaic (PV) generation based on diurnal solar radiation curves and computes net grid demand.
"""

from typing import Dict, Any, List, Optional
from datetime import datetime
import math
import logging

logger = logging.getLogger("ml.renewable_forecast")


class SolarGenerationModel:
    """
    Simulates / estimates solar PV generation based on astronomical solar elevation
    and local PV system installed capacity.
    """
    def __init__(self, peak_capacity_kw: float = 120.0, efficiency: float = 0.82):
        self.peak_capacity_kw = peak_capacity_kw
        self.efficiency = efficiency

    def estimate_generation_kw(
        self,
        dt: datetime,
        cloud_cover_pct: float = 15.0,
        temperature_c: float = 25.0
    ) -> float:
        """
        Estimates solar power output in kW for a given timestamp.
        Returns 0.0 during night hours and a realistic bell-shaped generation curve during daylight.
        """
        hour = dt.hour + (dt.minute / 60.0)

        # Approximate daylight window: 06:00 to 18:00 (peak around 12:00 to 13:00)
        sunrise = 6.0
        sunset = 18.5

        if hour < sunrise or hour > sunset:
            return 0.0

        # Solar zenith angle / solar elevation curve approximation (normalized 0.0 to 1.0)
        daylight_duration = sunset - sunrise
        solar_progress = (hour - sunrise) / daylight_duration  # 0 to 1
        solar_factor = math.sin(solar_progress * math.pi) ** 1.3

        # Cloud attenuation factor
        cloud_factor = max(0.2, 1.0 - (cloud_cover_pct / 100.0) * 0.75)

        # Temperature derating factor (-0.4% per deg C above 25 deg C)
        temp_derating = 1.0 - max(0.0, (temperature_c - 25.0) * 0.004)

        estimated_kw = self.peak_capacity_kw * solar_factor * self.efficiency * cloud_factor * temp_derating
        return max(0.0, round(estimated_kw, 2))

    def forecast_horizon_kw(
        self,
        timestamps: List[datetime],
        cloud_cover_pct: float = 20.0
    ) -> List[Dict[str, Any]]:
        """
        Generates renewable forecast for a list of future timestamps.
        """
        results = []
        for dt in timestamps:
            gen_kw = self.estimate_generation_kw(dt, cloud_cover_pct=cloud_cover_pct)
            results.append({
                "timestamp": dt.isoformat(),
                "solar_generation_kw": gen_kw,
                "is_daylight": gen_kw > 0.0,
            })
        return results


def calculate_net_demand(
    gross_demand_kw: float,
    renewable_generation_kw: float
) -> Dict[str, float]:
    """
    Computes net electrical demand on the utility grid after local renewable self-consumption.
    """
    usable_solar = min(gross_demand_kw, renewable_generation_kw)
    net_grid_demand = max(0.0, gross_demand_kw - usable_solar)
    curtailed_solar = max(0.0, renewable_generation_kw - gross_demand_kw)

    return {
        "gross_demand_kw": round(gross_demand_kw, 2),
        "renewable_generation_kw": round(renewable_generation_kw, 2),
        "usable_renewable_kw": round(usable_solar, 2),
        "net_grid_demand_kw": round(net_grid_demand, 2),
        "curtailed_renewable_kw": round(curtailed_solar, 2),
    }
