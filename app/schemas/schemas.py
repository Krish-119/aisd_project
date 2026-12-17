"""
Pydantic Request and Response Schemas for API Validation.
"""

from typing import List, Optional, Dict, Any
from datetime import datetime
from pydantic import BaseModel, Field, ConfigDict


# --- Base Response Schema ---
class HealthResponse(BaseModel):
    status: str
    environment: str
    database: str
    timestamp: datetime


# --- Consumption Schemas ---
class ReadingCreate(BaseModel):
    zone_id: str = Field(default="ZONE_EAST_01", min_length=1)
    timestamp: Optional[datetime] = Field(default_factory=datetime.utcnow)
    consumption_kw: float = Field(ge=0.0, description="Electrical consumption in Kilowatts (kW)")
    voltage_v: Optional[float] = Field(default=230.0, ge=100.0, le=500.0)
    power_factor: Optional[float] = Field(default=0.95, ge=0.5, le=1.0)
    is_simulated: Optional[bool] = Field(default=True)


class ReadingResponse(BaseModel):
    id: int
    zone_id: str
    timestamp: datetime
    consumption_kw: float
    voltage_v: Optional[float]
    power_factor: Optional[float]
    is_simulated: bool
    is_anomaly: bool
    anomaly_score: Optional[float]

    model_config = ConfigDict(from_attributes=True)


class ConsumptionSummary(BaseModel):
    zone_id: str
    total_records: int
    latest_reading: Optional[ReadingResponse]
    current_consumption_kw: float


# --- Forecast Schemas ---
class ForecastPoint(BaseModel):
    timestamp: str
    predicted_demand_kw: float
    lower_bound_kw: float
    upper_bound_kw: float
    horizon_step: int


class ForecastResponse(BaseModel):
    zone_id: str
    model_version: str
    forecast_generated_at: datetime
    horizon_hours: int
    forecasts: List[ForecastPoint]


class ForecastRunRequest(BaseModel):
    zone_id: str = Field(default="ZONE_EAST_01")
    horizon_hours: int = Field(default=24, ge=1, le=72)


# --- Anomaly Schemas ---
class AnomalyResponse(BaseModel):
    id: int
    zone_id: str
    timestamp: datetime
    consumption_kw: float
    anomaly_score: float
    severity: str
    details: Optional[str]
    is_resolved: bool

    model_config = ConfigDict(from_attributes=True)


class AnomalyCheckRequest(BaseModel):
    consumption_kw: float = Field(gt=0.0)
    timestamp: Optional[datetime] = None
    zone_id: str = "ZONE_EAST_01"


class AnomalyCheckResponse(BaseModel):
    is_anomaly: bool
    anomaly_score: float
    severity: str
    expected_mean_kw: Optional[float] = None
    z_score: Optional[float] = None
    details: str


# --- Grid Status Schemas ---
class GridStatusResponse(BaseModel):
    zone_id: str
    grid_capacity_kw: float
    current_load_kw: float
    current_net_load_kw: float
    renewable_generation_kw: float
    forecast_peak_kw: float
    current_utilization_pct: float
    net_utilization_pct: float
    forecast_utilization_pct: float
    remaining_capacity_kw: float
    potential_overload_kw: float
    overload_warning: bool
    status: str
    message: str


# --- Optimization Schemas ---
class DeviceScheduleSummary(BaseModel):
    device_id: str
    name: str
    power_kw: float
    original_hours: List[int]
    optimized_hours: List[int]
    is_shifted: bool


class OptimizationRunRequest(BaseModel):
    zone_id: str = Field(default="ZONE_EAST_01")
    grid_capacity_kw: Optional[float] = Field(default=600.0, gt=0.0)
    horizon_hours: int = Field(default=24, ge=12, le=48)
    use_time_of_use_rates: bool = Field(default=True)


class OptimizationResponse(BaseModel):
    status: str
    is_feasible: bool
    grid_capacity_kw: float
    original_peak_kw: float
    optimized_peak_kw: Optional[float] = None
    peak_reduction_kw: Optional[float] = None
    peak_reduction_pct: Optional[float] = None
    cost_savings_usd: Optional[float] = None
    cost_savings_pct: Optional[float] = None
    original_load_curve: Optional[List[float]] = None
    optimized_load_curve: Optional[List[float]] = None
    baseline_curve: Optional[List[float]] = None
    device_schedules: Optional[Dict[str, List[float]]] = None
    rescheduled_devices: Optional[List[DeviceScheduleSummary]] = None
    message: Optional[str] = None


# --- Dashboard Aggregation Schema ---
class DevicePowerReading(BaseModel):
    name: str
    power_w: Optional[float] = None
    timestamp: Optional[datetime] = None
    is_simulated: Optional[bool] = None


class DashboardSummaryResponse(BaseModel):
    zone_id: str
    grid_status: GridStatusResponse
    latest_reading: Optional[ReadingResponse]
    total_anomalies_detected: int
    recent_anomalies: List[AnomalyResponse]
    recent_consumption_history: List[ReadingResponse]
    upcoming_forecasts: List[ForecastPoint]
    latest_optimization: Optional[OptimizationResponse] = None
    device_readings: List[DevicePowerReading] = Field(default_factory=list)
