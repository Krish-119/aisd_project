"""
Energy Consumption Ingestion & Retrieval Router.
"""

from typing import List, Optional
from datetime import datetime
from fastapi import APIRouter, Depends, Query, status, HTTPException
from sqlalchemy.orm import Session

from app.database import get_db
from app.repositories.energy_repository import EnergyRepository
from app.schemas.schemas import ReadingCreate, ReadingResponse
from ml.anomaly_detection import EnergyAnomalyDetector

router = APIRouter(prefix="/energy", tags=["Electricity Consumption"])
anomaly_detector = EnergyAnomalyDetector()


@router.post("/consumption", response_model=ReadingResponse, status_code=status.HTTP_201_CREATED)
def ingest_reading(
    payload: ReadingCreate,
    db: Session = Depends(get_db)
):
    repo = EnergyRepository(db)
    timestamp = payload.timestamp or datetime.utcnow()
    zone = repo.get_or_create_zone(payload.zone_id)

    # Real-Time Anomaly Inference
    is_anomaly = False
    anomaly_score = 0.0
    model_result = None
    if anomaly_detector.is_ready:
        try:
            model_result = anomaly_detector.evaluate_reading(payload.consumption_kw, timestamp)
        except Exception:
            model_result = None  # Capacity check remains available if inference fails.

    capacity_overload = payload.consumption_kw > zone.capacity_kw
    if capacity_overload:
        is_anomaly = True
        anomaly_score = round((payload.consumption_kw - zone.capacity_kw) / zone.capacity_kw, 4)
        severity = "HIGH"
        details = "Capacity-rule alert: load exceeds the zone rating; statistical model result is separate."
    elif model_result and model_result["is_anomaly"]:
        is_anomaly = True
        anomaly_score = model_result["anomaly_score"]
        severity = model_result["severity"]
        details = model_result["details"]
    if is_anomaly:
        repo.record_anomaly(
            zone_id=payload.zone_id,
            timestamp=timestamp,
            consumption_kw=payload.consumption_kw,
            anomaly_score=anomaly_score,
            severity=severity,
            details=details,
        )

    reading = repo.create_reading(
        zone_id=payload.zone_id,
        timestamp=timestamp,
        consumption_kw=payload.consumption_kw,
        voltage_v=payload.voltage_v or 230.0,
        power_factor=payload.power_factor or 0.95,
        is_simulated=payload.is_simulated if payload.is_simulated is not None else True,
        is_anomaly=is_anomaly,
        anomaly_score=anomaly_score,
    )
    return reading


@router.get("/consumption", response_model=List[ReadingResponse])
def get_consumption_history(
    zone_id: Optional[str] = Query(None, description="Optional zone ID filter"),
    limit: int = Query(100, ge=1, le=1000),
    offset: int = Query(0, ge=0),
    db: Session = Depends(get_db)
):
    repo = EnergyRepository(db)
    return repo.get_readings(zone_id=zone_id, limit=limit, offset=offset)


@router.get("/consumption/latest", response_model=ReadingResponse)
def get_latest_consumption(
    zone_id: str = Query("ZONE_EAST_01", description="Zone identifier"),
    db: Session = Depends(get_db)
):
    repo = EnergyRepository(db)
    reading = repo.get_latest_reading(zone_id=zone_id)
    if not reading:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"No consumption records found for zone {zone_id}"
        )
    return reading
