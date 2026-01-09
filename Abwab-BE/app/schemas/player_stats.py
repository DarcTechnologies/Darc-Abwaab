# app/schemas/player_stats.py
from typing import List
from uuid import UUID
from pydantic import BaseModel, Field

class PlayerStatIn(BaseModel):
    sid: str = Field(..., description="Model player ID like 'P001'")
    team_id: str = Field(..., description="Model team ID like 'T01'")
    shooting: int
    blocking: int
    goal_count: int
    possession_percent: float
    passes: int

class PlayerStatsPayload(BaseModel):
    match_id: UUID
    players: List[PlayerStatIn]
