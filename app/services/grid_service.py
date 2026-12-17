"""
Grid Capacity and Overload Analysis Service.
Monitors current and projected transformer / feeder loading against configured limits.
"""

from typing import Dict, Any, Optional
import logging

logger = logging.getLogger("app.services.grid_service")


class GridCapacityService:
    """
    Evaluates grid headroom and generates early warnings for potential transformer overloads.
    """
    def __init__(self, default_capacity_kw: float = 600.0):
        self.default_capacity_kw = default_capacity_kw

    def evaluate_grid_status(
        self,
        current_load_kw: float,
        forecast_peak_kw: float,
        grid_capacity_kw: Optional[float] = None,
        renewable_generation_kw: float = 0.0,
        zone_id: str = "ZONE_EAST_01"
    ) -> Dict[str, Any]:
        """
        Calculates grid utilization, headroom, and overload warnings.
        
        Args:
            current_load_kw: Current real-time electrical demand (kW).
            forecast_peak_kw: Highest forecasted demand within the next horizon (kW).
            grid_capacity_kw: Configured transformer / feeder capacity limit (kW).
            renewable_generation_kw: Current local solar / renewable generation (kW).
            zone_id: Electrical feeder or distribution substation zone.
            
        Returns:
            Dictionary with comprehensive grid status and alert level.
        """
        capacity = grid_capacity_kw if (grid_capacity_kw is not None and grid_capacity_kw > 0) else self.default_capacity_kw
        precision = 6 if capacity < 1 else 2

        # Net load after renewable offsetting
        current_net_load_kw = max(0.0, current_load_kw - renewable_generation_kw)
        
        # Utilization percentages
        current_utilization_pct = round((current_load_kw / capacity) * 100.0, 2)
        net_utilization_pct = round((current_net_load_kw / capacity) * 100.0, 2)
        forecast_utilization_pct = round((forecast_peak_kw / capacity) * 100.0, 2)

        # Headroom (Remaining margin)
        remaining_current_kw = round(capacity - current_load_kw, precision)
        remaining_forecast_kw = round(capacity - forecast_peak_kw, precision)

        # Overload amounts
        current_overload_kw = max(0.0, round(current_load_kw - capacity, precision))
        potential_forecast_overload_kw = max(0.0, round(forecast_peak_kw - capacity, precision))

        # Alert Level Categorization
        if current_overload_kw > 0:
            status = "CRITICAL_CURRENT_OVERLOAD"
            overload_warning = True
            message = f"CRITICAL: Real-time grid demand ({current_load_kw:.1f} kW) exceeds rated capacity ({capacity:.1f} kW) by {current_overload_kw:.1f} kW!"
        elif potential_forecast_overload_kw > 0:
            status = "WARNING_PREDICTED_OVERLOAD"
            overload_warning = True
            message = f"WARNING: Forecasted peak load ({forecast_peak_kw:.1f} kW) is projected to exceed capacity ({capacity:.1f} kW) by {potential_forecast_overload_kw:.1f} kW. Flexible load shifting recommended."
        elif forecast_utilization_pct >= 85.0:
            status = "CAUTION_HIGH_DEMAND"
            overload_warning = False
            message = f"CAUTION: Grid utilization approaching threshold ({forecast_utilization_pct:.1f}%). Headroom is {remaining_forecast_kw:.1f} kW."
        else:
            status = "NORMAL"
            overload_warning = False
            message = f"Grid operating within safe parameters. Headroom: {remaining_current_kw:.1f} kW ({current_utilization_pct:.1f}% utilized)."

        if capacity < 1:
            if current_overload_kw > 0:
                message = (f"Measured load {current_load_kw * 1000:.1f} W exceeds the configured demo budget "
                           f"{capacity * 1000:.1f} W by {current_overload_kw * 1000:.1f} W.")
            else:
                message = (f"Measured load {current_load_kw * 1000:.1f} W; demo budget {capacity * 1000:.1f} W. "
                           f"Remaining margin {remaining_current_kw * 1000:.1f} W.")

        return {
            "zone_id": zone_id,
            "grid_capacity_kw": capacity,
            "current_load_kw": round(current_load_kw, precision),
            "current_net_load_kw": round(current_net_load_kw, precision),
            "renewable_generation_kw": round(renewable_generation_kw, precision),
            "forecast_peak_kw": round(forecast_peak_kw, precision),
            "current_utilization_pct": current_utilization_pct,
            "net_utilization_pct": net_utilization_pct,
            "forecast_utilization_pct": forecast_utilization_pct,
            "remaining_capacity_kw": remaining_current_kw,
            "potential_overload_kw": potential_forecast_overload_kw,
            "overload_warning": overload_warning,
            "status": status,
            "message": message,
        }
