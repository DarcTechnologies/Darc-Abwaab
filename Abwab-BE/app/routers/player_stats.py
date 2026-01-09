from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import text
from pydantic import UUID4
from app.core.db import get_session as get_db

router = APIRouter(prefix="/player", tags=["player-stats"])

@router.get("/stats")
async def get_player_stats(
    match_id: UUID4 = Query(...),
    player_id: UUID4 = Query(...),  # Real player ID (c_player_id)
    db: AsyncSession = Depends(get_db)
):
    # Ensure match exists
    match_check = await db.execute(text("SELECT 1 FROM public.matches WHERE id = :mid"), {"mid": str(match_id)})
    if not match_check.scalar():
        raise HTTPException(status_code=404, detail="Match not found")

    # Fetch aggregated player stats for the real player in the given match
    query = """
    SELECT
        mp.c_player_id, 
        SUM(ps.shooting) AS total_shooting, 
        SUM(ps.goal_count) AS total_goals, 
        AVG(ps.percent_possession) AS avg_possession,
        MAX(ps.created_at) AS latest_stats_time
    FROM public.match_player_mapping mp
    JOIN public.player_model_stats ps
        ON mp.m_player_id = ps.m_player_id
    WHERE mp.c_player_id = :player_id
        AND mp.match_id = :match_id
    GROUP BY mp.c_player_id;
    """
    
    result = await db.execute(text(query), {"player_id": str(player_id), "match_id": str(match_id)})
    stats = result.fetchone()

    if not stats:
        raise HTTPException(status_code=404, detail="Player stats not found for this match")

    return {
        "match_id": str(match_id),
        "player_id": str(player_id),
        "total_shooting": stats.total_shooting,
        "total_goals": stats.total_goals,
        "avg_possession": stats.avg_possession,
        "latest_stats_time": stats.latest_stats_time.isoformat() if stats.latest_stats_time else None
    }
