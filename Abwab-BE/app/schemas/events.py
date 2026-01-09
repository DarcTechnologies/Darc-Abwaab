from pydantic import BaseModel, Field, UUID4, conint, constr
from typing import List, Optional, Dict, Any

class GranularEventIn(BaseModel):
    event_type: str = Field(..., description="e.g., 'pass' or 'shot'")
    m_player_id: conint(ge=0)
    m_team_id: constr(strip_whitespace=True, min_length=1, max_length=1)
    clock_hms: str = Field(..., description="HH:MM:SS")
    details: Dict[str, Any] = Field(default_factory=dict)

    class Config:
        extra = "ignore"

class MatchEventsPayload(BaseModel):
    match_id: UUID4
    events: List[GranularEventIn]

    class Config:
        extra = "ignore"
