from typing import List, Dict, Any
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import text
from uuid import UUID

from app.core.db import get_session

router = APIRouter(prefix="/get", tags=["goals"])

# ... your existing ingest code here ...


@router.get("/match-goals/{match_id}")
async def get_match_goals_for_match(
    match_id: UUID,
    db: AsyncSession = Depends(get_session),
):
    """
    Return all goals for a given match_id (model-level info).

    Later you can extend this with joins to real players/teams via mapping tables.
    """
    # First, ensure the match exists (same as in ingest)
    result = await db.execute(
        text("SELECT 1 FROM public.matches WHERE id = :match_id"),
        {"match_id": str(match_id)},
    )
    if not result.scalar():
        raise HTTPException(status_code=404, detail="Match not found")

    # Fetch goals for this match
    rows = await db.execute(
        text(
            """
            SELECT
                match_id,
                m_team_id,
                m_player_id,
                clock_hms
            FROM public.match_goals
            WHERE match_id = :match_id
            ORDER BY clock_hms
            """
        ),
        {"match_id": str(match_id)},
    )

    goals: List[Dict[str, Any]] = [dict(row) for row in rows.mappings().all()]

    return {
        "match_id": str(match_id),
        "total_goals": len(goals),
        "goals": goals,
    }


from uuid import UUID
from sqlalchemy import text
from fastapi import HTTPException, Depends
from sqlalchemy.ext.asyncio import AsyncSession
from app.core.db import get_session

@router.get("/player-goals/{player_id}")
async def get_goals_for_player(
    player_id: UUID,   # REAL player UUID
    db: AsyncSession = Depends(get_session),
):
    """
    Return all goals for a specific *real* player using match_player_mapping.

    match_player_mapping columns (relevant):
      - match_id
      - m_team_id
      - m_player_id
      - c_player_id  (real/original player UUID)
    """

    # 1) Check if this real player has any mapping entries
    mapping_check = await db.execute(
        text(
            """
            SELECT 1
            FROM public.match_player_mapping
            WHERE c_player_id = :player_id
            LIMIT 1
            """
        ),
        {"player_id": str(player_id)},
    )

    if not mapping_check.scalar():
        raise HTTPException(
            status_code=404,
            detail="No mapped goals found for this player_id",
        )

    # 2) Fetch all the goals using the mapping table
    rows = await db.execute(
        text(
            """
            SELECT
                mg.match_id,
                mg.m_team_id,
                mg.m_player_id,
                mg.clock_hms,
                mpm.c_player_id AS player_id
            FROM public.match_goals mg
            JOIN public.match_player_mapping mpm
              ON mpm.match_id    = mg.match_id
             AND mpm.m_team_id   = mg.m_team_id
             AND mpm.m_player_id = mg.m_player_id
            WHERE mpm.c_player_id = :player_id
            ORDER BY mg.match_id, mg.clock_hms
            """
        ),
        {"player_id": str(player_id)},
    )

    goals = [dict(row) for row in rows.mappings().all()]

    return {
        "player_id": str(player_id),
        "total_goals": len(goals),
        "goals": goals,
    }
