from typing import List
from uuid import UUID
from pydantic import BaseModel, Field

class GoalIn(BaseModel):
    sid: str = Field(..., description="Model player id, e.g. 'P006'")
    team_id: str = Field(..., description="Model team id, e.g. 'T01'")
    timestamp: str = Field(..., description="Clock time HH:MM:SS, e.g. '00:15:18'")

class MatchGoalsPayload(BaseModel):
    match_id: UUID
    goals: List[GoalIn]
