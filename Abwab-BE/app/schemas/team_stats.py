# app/schemas/team_stats.py
from typing import List
from uuid import UUID
from pydantic import BaseModel, Field

class TeamStatIn(BaseModel):
    team_id: str = Field(..., description="Model team id, e.g. 'T01'")
    goals: int
    blocks: int
    shots: int
    possession_percent: float
    passes: int

class TeamStatsPayload(BaseModel):
    match_id: UUID
    teams: List[TeamStatIn]
