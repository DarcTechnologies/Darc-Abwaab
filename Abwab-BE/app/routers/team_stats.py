from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import text
from pydantic import UUID4
from app.core.db import get_session as get_db

router = APIRouter(prefix="/team", tags=["team-stats"])

@router.get("/stats")
async def get_team_stats(
    match_id: UUID4 = Query(...),  # Match ID to fetch stats for
    team_id: UUID4 = Query(...),  # Real team ID (c_team_id)
    db: AsyncSession = Depends(get_db)
):
    # Ensure match exists
    match_check = await db.execute(text("SELECT 1 FROM public.matches WHERE id = :mid"), {"mid": str(match_id)})
    if not match_check.scalar():
        raise HTTPException(status_code=404, detail="Match not found")

    # Fetch the team stats for the match
    query = """
    SELECT 
        tm.c_team_id AS team_id, 
        ts.goals,
        ts.blocks,
        ts.shots,
        ts.possession_percentage
    FROM public.match_team_mapping tm
    JOIN public.team_model_stats ts
        ON tm.m_team_id = ts.m_team_id
    WHERE tm.c_team_id = :real_team_id
        AND tm.match_id = :match_id;
    """
    
    result = await db.execute(text(query), {"real_team_id": str(team_id), "match_id": str(match_id)})
    stats = result.fetchall()

    if not stats:
        raise HTTPException(status_code=404, detail="Team stats not found for this match")

    # Organize stats into a format that can be returned as JSON
    team_stats = [
        {
            "team_id": row.team_id,
            "goals": row.goals,
            "blocks": row.blocks,
            "shots": row.shots,
            "possession_percent": row.possession_percentage
        }
        for row in stats
    ]

    return {
        "match_id": str(match_id),
        "team_stats": team_stats
    }
