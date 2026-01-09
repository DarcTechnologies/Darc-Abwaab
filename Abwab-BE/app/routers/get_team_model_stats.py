# # app/routers/fetch_team_stats.py

# from fastapi import APIRouter, Depends, HTTPException, Query
# from pydantic import UUID4
# from typing import Literal, Optional, Any
# from sqlalchemy.ext.asyncio import AsyncSession
# from sqlalchemy import text
# from datetime import datetime

# from app.core.db import get_session as get_db

# router = APIRouter(prefix="/ingest", tags=["team-model-stats"])


# # ----------------- helpers -----------------

# async def _ensure_match(db: AsyncSession, match_id: UUID4) -> None:
#     """Raise 404 if match_id doesn't exist."""
#     r = await db.execute(text("SELECT 1 FROM public.matches WHERE id = :mid"), {"mid": str(match_id)})
#     if r.scalar() is None:
#         raise HTTPException(status_code=404, detail="Match not found")


# def _as_iso(ts: Any) -> Optional[str]:
#     if isinstance(ts, datetime):
#         return ts.isoformat()
#     return str(ts) if ts is not None else None


# # =========================================================
# # GET: Team model stats for a specific match & team
# # - Required: match_id, m_team_id ('A' or 'B')
# # - Returns one row with mapping's c_team_id if available
# # =========================================================
# @router.get("/team-model-stats")
# async def get_team_model_stats(
#     match_id: UUID4 = Query(..., description="Match ID"),
#     m_team_id: Literal["A", "B","C"] = Query(..., description="Team ID ('A' or 'B')"),
#     db: AsyncSession = Depends(get_db),
# ):
#     # Ensure match exists
#     await _ensure_match(db, match_id)

#     # Fetch stats for that specific team in that match
#     sql = text("""
#         SELECT
#           tms.id,
#           tms.match_id,
#           tms.m_team_id,
#           mtm.c_team_id,                     -- may be NULL if not mapped yet
#           tms.goals,
#           tms.blocks,
#           tms.shots,
#           tms.passes,                        -- included
#           tms.possession_percentage,
#           tms.created_at
#         FROM public.team_model_stats tms
#         LEFT JOIN public.match_team_mapping mtm
#           ON mtm.match_id  = tms.match_id
#          AND mtm.m_team_id = tms.m_team_id
#         WHERE tms.match_id = :mid
#           AND tms.m_team_id = :tid
#         LIMIT 1
#     """)

#     row = (await db.execute(sql, {"mid": str(match_id), "tid": m_team_id})).mappings().first()
#     if not row:
#         raise HTTPException(status_code=404, detail="Team stats not found for this match/team.")

#     return {
#         "id": str(row["id"]),
#         "match_id": str(row["match_id"]),
#         "m_team_id": row["m_team_id"],
#         "c_team_id": str(row["c_team_id"]) if row["c_team_id"] else None,
#         "goals": row["goals"],
#         "blocks": row["blocks"],
#         "shots": row["shots"],
#         "passes": row["passes"],
#         "possession_percentage": row["possession_percentage"],
#         "created_at": _as_iso(row["created_at"]),
#     }






# app/routers/get_team_final_stats.py

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import UUID4
from typing import Literal, Optional, Any
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import text
from app.core.db import get_session as get_db

router = APIRouter(prefix="/get", tags=["team-model-stats"])

async def _ensure_match(db: AsyncSession, match_id: UUID4) -> None:
    r = await db.execute(text("SELECT 1 FROM public.matches WHERE id = :mid"), {"mid": str(match_id)})
    if r.scalar() is None:
        raise HTTPException(status_code=404, detail="Match not found")

@router.get("/team-model-stats")
async def get_team_final_stats(
    match_id: UUID4 = Query(..., description="Match ID"),
    m_team_id: Literal["A", "B"] = Query(..., description="Team letter ('A' or 'B')"),
    db: AsyncSession = Depends(get_db),
):
    """
    Final team totals built from *mapped player fragments* (A/B/C), rolled into the real team.
    - Uses match_rosters (preferred) to resolve player -> team for the match.
    - Falls back to match_team_mapping when roster is unavailable.
    - Requires team mapping for A/B to exist.
    """

    await _ensure_match(db, match_id)

    sql = text("""
        WITH target_team AS (
            SELECT c_team_id
            FROM public.match_team_mapping
            WHERE match_id = :mid AND m_team_id = :letter
            LIMIT 1
        ),
        per_team AS (
            SELECT
                pms.match_id,
                COALESCE(mr.team_id, mtm.c_team_id) AS c_team_id,  -- resolve final team
                SUM(COALESCE(pms.shooting, 0))        AS shooting,
                SUM(COALESCE(pms.blocking, 0))        AS blocking,
                SUM(COALESCE(pms.goal_count, 0))      AS goals,
                SUM(COALESCE(pms.passes, 0))          AS passes,
                AVG(pms.percent_possesion)            AS avg_possession_percentage
            FROM public.player_model_stats pms
            JOIN public.match_player_mapping mpm
              ON mpm.match_id    = pms.match_id
             AND mpm.m_team_id   = pms.m_team_id
             AND mpm.m_player_id = pms.m_player_id
            LEFT JOIN public.match_rosters mr
              ON mr.match_id = pms.match_id
             AND mr.player_id = mpm.c_player_id
            LEFT JOIN public.match_team_mapping mtm
              ON mtm.match_id  = pms.match_id
             AND mtm.m_team_id = pms.m_team_id
            WHERE pms.match_id = :mid
            GROUP BY pms.match_id, COALESCE(mr.team_id, mtm.c_team_id)
        )
        SELECT
            pt.c_team_id,
            pt.shooting,
            pt.blocking,
            pt.goals,
            pt.passes,
            pt.avg_possession_percentage
        FROM per_team pt
        JOIN target_team tt ON tt.c_team_id = pt.c_team_id
        LIMIT 1
    """)

    row = (await db.execute(sql, {"mid": str(match_id), "letter": m_team_id})).mappings().first()

    if not row:
        # Either the team mapping for A/B isn't set, or no mapped player stats yet.
        raise HTTPException(
            status_code=404,
            detail="No final team totals found. Ensure team mapping (A/B) exists and players are mapped."
        )

    return {
        "match_id": str(match_id),
        "m_team_id": m_team_id,
        "c_team_id": str(row["c_team_id"]),
        "total_shots": int(row["shooting"] or 0),
        "total_blocks": int(row["blocking"] or 0),
        "total_goals": int(row["goals"] or 0),
        "total_passes": int(row["passes"] or 0),
        "avg_possession_percentage": float(row["avg_possession_percentage"] or 0.0)
    }
