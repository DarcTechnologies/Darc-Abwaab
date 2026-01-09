# app/routers/get_player_model_stats.py

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import UUID4
from typing import Optional, Any
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import text
from datetime import datetime

from app.core.db import get_session as get_db

router = APIRouter(prefix="/get", tags=["player-model-stats"])


# ----------------- helpers -----------------

async def _ensure_match(db: AsyncSession, match_id: UUID4) -> None:
    """Raise 404 if match_id doesn't exist."""
    r = await db.execute(text("SELECT 1 FROM public.matches WHERE id = :mid"), {"mid": str(match_id)})
    if r.scalar() is None:
        raise HTTPException(status_code=404, detail="Match not found")


def _as_iso(ts: Any) -> Optional[str]:
    if isinstance(ts, datetime):
        return ts.isoformat()
    return str(ts) if ts is not None else None


# =========================================================
# GET: Combined player stats for a specific player (mapped)
# Supports query by either c_player_id or m_player_id
# =========================================================
@router.get("/player-model-stats")
async def get_player_model_stats(
    match_id: UUID4 = Query(..., description="Match ID"),
    c_player_id: Optional[UUID4] = Query(None, description="Real academy player ID"),
    m_player_id: Optional[int] = Query(None, ge=0, description="Model player ID (used if mapping not yet known)"),
    db: AsyncSession = Depends(get_db),
):
    """
    Fetch player model stats for a given match.
    - If you pass c_player_id → combines all m_player_ids mapped to that player.
    - If you pass m_player_id → first resolves its c_player_id, then aggregates.
    """

    # Ensure match exists
    await _ensure_match(db, match_id)

    # Step 1: Resolve c_player_id if only m_player_id is provided
    if not c_player_id and m_player_id is not None:
        map_sql = text("""
            SELECT c_player_id
            FROM public.match_player_mapping
            WHERE match_id = :mid AND m_player_id = :pid
            LIMIT 1
        """)
        res = await db.execute(map_sql, {"mid": str(match_id), "pid": m_player_id})
        row = res.mappings().first()
        if not row or not row["c_player_id"]:
            raise HTTPException(status_code=409, detail="No mapping found for this m_player_id in the match.")
        c_player_id = row["c_player_id"]

    if not c_player_id:
        raise HTTPException(status_code=400, detail="Either c_player_id or m_player_id must be provided.")

    # Step 2: Aggregate all stats for this c_player_id (across all mapped m_player_ids)
    sql = text("""
        SELECT
            mpm.c_player_id,
            SUM(pms.goal_count) AS total_goals,
            SUM(pms.blocking) AS total_blocks,
            SUM(pms.shooting) AS total_shots,
            SUM(pms.passes) AS total_passes,
            AVG(pms.percent_possesion) AS avg_possession_percentage
        FROM public.player_model_stats pms
        JOIN public.match_player_mapping mpm
          ON mpm.match_id = pms.match_id
         AND mpm.m_team_id = pms.m_team_id
         AND mpm.m_player_id = pms.m_player_id
        WHERE pms.match_id = :mid
          AND mpm.c_player_id = :cid
        GROUP BY mpm.c_player_id
    """)

    res = await db.execute(sql, {"mid": str(match_id), "cid": str(c_player_id)})
    row = res.mappings().first()
    if not row:
        raise HTTPException(status_code=404, detail="No player stats found for this mapped player.")

    return {
        "match_id": str(match_id),
        "c_player_id": str(row["c_player_id"]),
        "total_goals": int(row["total_goals"] or 0),
        "total_blocks": int(row["total_blocks"] or 0),
        "total_shots": int(row["total_shots"] or 0),
        "total_passes": int(row["total_passes"] or 0),
        "avg_possession_percentage": float(row["avg_possession_percentage"] or 0.0),
    }
