"""
Anomaly Monitoring Router using Isolation Forest.
"""

from typing import List, Optional
from datetime import datetime, timezone
from fastapi import APIRouter, Depends, Query, status, HTTPException
from sqlalchemy.orm import Session

from app.database import get_db
from app.repositories.energy_repository import EnergyRepository
from app.schemas.schemas import AnomalyResponse, AnomalyCheckRequest, AnomalyCheckResponse
from ml.anomaly_detection import EnergyAnomalyDetector

router = APIRouter(prefix="/anomalies", tags=["Anomaly Detection"])
detector = EnergyAnomalyDetector()


@router.get("", response_model=List[AnomalyResponse])
def get_anomalies(
    zone_id: Optional[str] = Query(None, description="Optional zone ID filter"),
    limit: int = Query(50, ge=1, le=500),
    db: Session = Depends(get_db)
):
    repo = EnergyRepository(db)
    return repo.get_anomalies(zone_id=zone_id, limit=limit)


@router.post("/check", response_model=AnomalyCheckResponse)
def check_anomaly_on_the_fly(payload: AnomalyCheckRequest, db: Session = Depends(get_db)):
    capacity = EnergyRepository(db).get_or_create_zone(payload.zone_id).capacity_kw
    if payload.consumption_kw > capacity:
        return AnomalyCheckResponse(
            is_anomaly=True, anomaly_score=round((payload.consumption_kw - capacity) / capacity, 4),
            severity="HIGH", details="Capacity-rule alert: load exceeds the zone rating; statistical model result is separate.",
        )
    if not detector.is_ready:
        return AnomalyCheckResponse(
            is_anomaly=False, anomaly_score=0.0, severity="NORMAL",
            details="No capacity breach. Statistical anomaly model is unavailable.",
        )
    ts = payload.timestamp or datetime.now(timezone.utc)
    res = detector.evaluate_reading(payload.consumption_kw, ts)
    return AnomalyCheckResponse(**res)
