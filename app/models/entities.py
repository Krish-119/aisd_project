"""
SQLAlchemy 2.0 ORM Entity Definitions for Energy Grid Management.
"""

from datetime import datetime, timezone
from sqlalchemy import (
    Column,
    Integer,
    String,
    Float,
    Boolean,
    DateTime,
    ForeignKey,
    Text,
    Index,
)
from sqlalchemy.orm import relationship
from app.database import Base


def _utcnow():
    """Timezone-aware UTC now — used as SQLAlchemy column default."""
    return datetime.now(timezone.utc)


class Zone(Base):
    __tablename__ = "zones"

    id = Column(String(50), primary_key=True, index=True)
    name = Column(String(100), nullable=False)
    capacity_kw = Column(Float, nullable=False, default=600.0)
    location = Column(String(100), nullable=True)
    created_at = Column(DateTime(timezone=True), default=_utcnow)

    # Relationships
    readings = relationship("EnergyConsumption", back_populates="zone", cascade="all, delete-orphan")
    predictions = relationship("Prediction", back_populates="zone", cascade="all, delete-orphan")
    anomalies = relationship("Anomaly", back_populates="zone", cascade="all, delete-orphan")
    devices = relationship("LoadDevice", back_populates="zone", cascade="all, delete-orphan")
    optimizations = relationship("OptimizationResult", back_populates="zone", cascade="all, delete-orphan")


class EnergyConsumption(Base):
    __tablename__ = "energy_consumption"

    id = Column(Integer, primary_key=True, autoincrement=True, index=True)
    zone_id = Column(String(50), ForeignKey("zones.id"), nullable=False, index=True)
    timestamp = Column(DateTime(timezone=True), nullable=False, index=True)
    consumption_kw = Column(Float, nullable=False)
    voltage_v = Column(Float, nullable=True, default=230.0)
    power_factor = Column(Float, nullable=True, default=0.95)
    is_simulated = Column(Boolean, nullable=False, default=True)
    is_anomaly = Column(Boolean, nullable=False, default=False)
    anomaly_score = Column(Float, nullable=True, default=0.0)
    created_at = Column(DateTime(timezone=True), default=_utcnow)

    zone = relationship("Zone", back_populates="readings")

    __table_args__ = (
        Index("idx_zone_timestamp", "zone_id", "timestamp"),
    )


class Prediction(Base):
    __tablename__ = "predictions"

    id = Column(Integer, primary_key=True, autoincrement=True, index=True)
    zone_id = Column(String(50), ForeignKey("zones.id"), nullable=False, index=True)
    forecast_timestamp = Column(DateTime(timezone=True), nullable=False, index=True)
    predicted_demand_kw = Column(Float, nullable=False)
    lower_bound_kw = Column(Float, nullable=True)
    upper_bound_kw = Column(Float, nullable=True)
    model_version = Column(String(50), nullable=False, default="xgboost_v1.0")
    horizon_hours = Column(Integer, nullable=False, default=24)
    created_at = Column(DateTime(timezone=True), default=_utcnow)

    zone = relationship("Zone", back_populates="predictions")


class Anomaly(Base):
    __tablename__ = "anomalies"

    id = Column(Integer, primary_key=True, autoincrement=True, index=True)
    zone_id = Column(String(50), ForeignKey("zones.id"), nullable=False, index=True)
    timestamp = Column(DateTime(timezone=True), nullable=False, index=True)
    consumption_kw = Column(Float, nullable=False)
    anomaly_score = Column(Float, nullable=False)
    severity = Column(String(20), nullable=False, default="MEDIUM")  # LOW, MEDIUM, HIGH
    details = Column(String(255), nullable=True)
    is_resolved = Column(Boolean, nullable=False, default=False)
    created_at = Column(DateTime(timezone=True), default=_utcnow)

    zone = relationship("Zone", back_populates="anomalies")


class LoadDevice(Base):
    __tablename__ = "load_devices"

    id = Column(Integer, primary_key=True, autoincrement=True, index=True)
    device_id = Column(String(50), nullable=False, unique=True, index=True)
    zone_id = Column(String(50), ForeignKey("zones.id"), nullable=False, index=True)
    name = Column(String(100), nullable=False)
    is_flexible = Column(Boolean, nullable=False, default=True)
    power_kw = Column(Float, nullable=False)
    duration_hours = Column(Integer, nullable=False)
    required_kwh = Column(Float, nullable=False)
    start_hour = Column(Integer, nullable=False, default=0)
    deadline_hour = Column(Integer, nullable=False, default=24)
    priority = Column(Integer, nullable=False, default=3)
    created_at = Column(DateTime(timezone=True), default=_utcnow)

    zone = relationship("Zone", back_populates="devices")


class OptimizationResult(Base):
    __tablename__ = "optimization_results"

    id = Column(Integer, primary_key=True, autoincrement=True, index=True)
    zone_id = Column(String(50), ForeignKey("zones.id"), nullable=False, index=True)
    timestamp = Column(DateTime(timezone=True), default=_utcnow, index=True)
    original_peak_kw = Column(Float, nullable=False)
    optimized_peak_kw = Column(Float, nullable=False)
    peak_reduction_kw = Column(Float, nullable=False)
    peak_reduction_pct = Column(Float, nullable=False)
    cost_savings_usd = Column(Float, nullable=True, default=0.0)
    cost_savings_pct = Column(Float, nullable=True, default=0.0)
    is_feasible = Column(Boolean, nullable=False, default=True)
    raw_result_json = Column(Text, nullable=True)
    created_at = Column(DateTime(timezone=True), default=_utcnow)

    zone = relationship("Zone", back_populates="optimizations")
