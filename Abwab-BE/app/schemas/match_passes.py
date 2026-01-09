from typing import List
from uuid import UUID
from pydantic import BaseModel, Field


class PassIn(BaseModel):
    passer: int
    team_from: str
    t_start: float
class MatchPassesPayload(BaseModel):
    match_id: UUID
    passes: List[PassIn]

    