"""Decision-support endpoint for the grid operations agent."""
from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.database import get_db
from app.repositories.energy_repository import EnergyRepository
from app.services.grid_operations_agent import GridOperationsAgent

router = APIRouter(prefix="/agent", tags=["Agentic Grid Operations"])


class AgentRunRequest(BaseModel):
    zone_id: str = Field(default="ZONE_EAST_01", min_length=1, max_length=50)
    grid_capacity_kw: float | None = Field(default=None, gt=0)


@router.post("/recommendation")
def create_recommendation(payload: AgentRunRequest, db: Session = Depends(get_db)):
    """Plan, execute and verify a recommendation. Never actuates equipment."""
    agent = GridOperationsAgent(EnergyRepository(db))
    return agent.run(payload.zone_id, payload.grid_capacity_kw)
