"""
Repository Layer for Energy Grid Database Operations using SQLAlchemy 2.0.
"""

from typing import List, Optional, Tuple
from datetime import datetime, timedelta, timezone
from sqlalchemy.orm import Session
from sqlalchemy import desc, func, asc

from app.models import (
    Zone,
    EnergyConsumption,
    Prediction,
    Anomaly,
    LoadDevice,
    OptimizationResult,
)


class EnergyRepository:
    def __init__(self, db: Session):
        self.db = db

    # --- Zone Operations ---
    def get_or_create_zone(self, zone_id: str, default_capacity: float = 600.0) -> Zone:
        zone = self.db.query(Zone).filter(Zone.id == zone_id).first()
        if not zone:
            zone = Zone(id=zone_id, name=f"Zone {zone_id}", capacity_kw=default_capacity)
            self.db.add(zone)
            self.db.commit()
            self.db.refresh(zone)
        return zone

    # --- Energy Consumption Operations ---
    def create_reading(
        self,
        zone_id: str,
        timestamp: datetime,
        consumption_kw: float,
        voltage_v: float = 230.0,
        power_factor: float = 0.95,
        is_simulated: bool = True,
        is_anomaly: bool = False,
        anomaly_score: float = 0.0,
    ) -> EnergyConsumption:
        self.get_or_create_zone(zone_id)
        reading = EnergyConsumption(
            zone_id=zone_id,
            timestamp=timestamp,
            consumption_kw=consumption_kw,
            voltage_v=voltage_v,
            power_factor=power_factor,
            is_simulated=is_simulated,
            is_anomaly=is_anomaly,
            anomaly_score=anomaly_score,
        )
        self.db.add(reading)
        self.db.commit()
        self.db.refresh(reading)
        return reading

    def get_readings(
        self,
        zone_id: Optional[str] = None,
        limit: int = 100,
        offset: int = 0
    ) -> List[EnergyConsumption]:
        q = self.db.query(EnergyConsumption)
        if zone_id:
            q = q.filter(EnergyConsumption.zone_id == zone_id)
        return q.order_by(desc(EnergyConsumption.timestamp)).offset(offset).limit(limit).all()

    def get_latest_reading(self, zone_id: str) -> Optional[EnergyConsumption]:
        return (
            self.db.query(EnergyConsumption)
            .filter(EnergyConsumption.zone_id == zone_id)
            .order_by(desc(EnergyConsumption.timestamp))
            .first()
        )

    def get_recent_history(self, zone_id: str, limit: int = 168) -> List[EnergyConsumption]:
        readings = (
            self.db.query(EnergyConsumption)
            .filter(EnergyConsumption.zone_id == zone_id)
            .order_by(desc(EnergyConsumption.timestamp))
            .limit(limit)
            .all()
        )
        # Return in ascending chronological order for time-series analysis
        return list(reversed(readings))

    # --- Anomaly Operations ---
    def record_anomaly(
        self,
        zone_id: str,
        timestamp: datetime,
        consumption_kw: float,
        anomaly_score: float,
        severity: str,
        details: str
    ) -> Anomaly:
        anomaly = Anomaly(
            zone_id=zone_id,
            timestamp=timestamp,
            consumption_kw=consumption_kw,
            anomaly_score=anomaly_score,
            severity=severity,
            details=details,
        )
        self.db.add(anomaly)
        self.db.commit()
        self.db.refresh(anomaly)
        return anomaly

    def get_anomalies(self, zone_id: Optional[str] = None, limit: int = 50) -> List[Anomaly]:
        q = self.db.query(Anomaly)
        if zone_id:
            q = q.filter(Anomaly.zone_id == zone_id)
        return q.order_by(desc(Anomaly.timestamp)).limit(limit).all()

    def get_total_anomalies_count(self, zone_id: Optional[str] = None) -> int:
        q = self.db.query(func.count(Anomaly.id))
        if zone_id:
            q = q.filter(Anomaly.zone_id == zone_id)
        return q.scalar() or 0

    # --- Predictions Operations ---
    def save_predictions(self, zone_id: str, forecasts: List[dict], horizon_hours: int = 24):
        # Clear previous predictions for this zone to avoid duplicate active windows
        self.db.query(Prediction).filter(Prediction.zone_id == zone_id).delete()
        for f in forecasts:
            dt = datetime.fromisoformat(f["timestamp"])
            pred = Prediction(
                zone_id=zone_id,
                forecast_timestamp=dt,
                predicted_demand_kw=f["predicted_demand_kw"],
                lower_bound_kw=f.get("lower_bound_kw"),
                upper_bound_kw=f.get("upper_bound_kw"),
                horizon_hours=horizon_hours,
            )
            self.db.add(pred)
        self.db.commit()

    def get_latest_predictions(self, zone_id: str) -> List[Prediction]:
        return (
            self.db.query(Prediction)
            .filter(Prediction.zone_id == zone_id)
            .order_by(asc(Prediction.forecast_timestamp))
            .all()
        )

    # --- Device & Optimization Operations ---
    def get_zone_devices(self, zone_id: str) -> List[LoadDevice]:
        return self.db.query(LoadDevice).filter(LoadDevice.zone_id == zone_id).all()

    def save_optimization_result(
        self,
        zone_id: str,
        res: dict,
        raw_json: Optional[str] = None
    ) -> OptimizationResult:
        opt = OptimizationResult(
            zone_id=zone_id,
            timestamp=datetime.now(timezone.utc),
            original_peak_kw=res["original_peak_kw"],
            optimized_peak_kw=res.get("optimized_peak_kw", res["original_peak_kw"]),
            peak_reduction_kw=res.get("peak_reduction_kw", 0.0),
            peak_reduction_pct=res.get("peak_reduction_pct", 0.0),
            cost_savings_usd=res.get("cost_savings_usd", 0.0),
            cost_savings_pct=res.get("cost_savings_pct", 0.0),
            is_feasible=res.get("is_feasible", True),
            raw_result_json=raw_json,
        )
        self.db.add(opt)
        self.db.commit()
        self.db.refresh(opt)
        return opt

    def get_latest_optimization(self, zone_id: str) -> Optional[OptimizationResult]:
        return (
            self.db.query(OptimizationResult)
            .filter(OptimizationResult.zone_id == zone_id)
            .order_by(desc(OptimizationResult.timestamp))
            .first()
        )
