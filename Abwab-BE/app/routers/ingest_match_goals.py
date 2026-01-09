from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import text
from uuid import UUID
from datetime import datetime

from app.core.db import get_session
from app.core.security import require_auth
from app.core.errors import safe_error_detail
from app.schemas.match_goals import MatchGoalsPayload

router = APIRouter(prefix="/ingest", tags=["goals"])


# Helper function to parse player ID from SID, e.g. "P005" -> 5
def parse_m_player_id(sid: str) -> int:
    digits = "".join(ch for ch in sid if ch.isdigit())
    if not digits:
        raise ValueError(f"SID has no digits: {sid!r}")
    player_id = int(digits)
    if player_id <= 0:
        raise ValueError(f"SID must contain a positive player number: {sid!r}")
    return player_id


def validate_timestamp_hms(ts: str) -> str:
    """
    Ensure timestamp is in HH:MM:SS format.
    Returns the same string if valid; raises ValueError if invalid.
    """
    try:
        # Just validate format; you can also store as time if your DB column is TIME
        datetime.strptime(ts, "%H:%M:%S")
        return ts
    except ValueError:
        raise ValueError(f"Invalid timestamp format (expected HH:MM:SS): {ts!r}")


@router.post("/match-goals")
async def ingest_match_goals(
    payload: MatchGoalsPayload,
    api_key: str = require_auth(),  # Require authentication
    db: AsyncSession = Depends(get_session),
):
    """
    Ingest model-detected goals.
    (SUPPRESSED: Client requested not to store goals for now)
    """
    # Short-circuit: Return early to suppress goal storage
    return {
        "match_id": str(payload.match_id),
        "received": len(payload.goals),
        "inserted": 0,
        "skipped_duplicates": 0,
        "problems": [],
        "note": "Goal ingestion is currently suppressed by client request."
    }

    # --- ORIGINAL CODE (COMMENTED OUT) ---
    # match_id: UUID = payload.match_id
    # if not payload.goals:
    #     return {
    #         "match_id": str(match_id),
    #         "received": 0,
    #         "inserted": 0,
    #         "skipped_duplicates": 0,
    #         "problems": [],
    #     }
    #
    # inserted = 0
    # skipped = 0
    # problems = []
    #
    # try:
    #     async with db.begin():
    #         result = await db.execute(
    #             text("SELECT 1 FROM public.matches WHERE id = :match_id"),
    #             {"match_id": str(match_id)},
    #         )
    #         if not result.scalar():
    #             raise HTTPException(status_code=404, detail="Match not found")
    #
    #         check_exists_stmt = text(
    #             "SELECT 1 FROM public.match_goals WHERE match_id = :match_id AND m_team_id = :m_team_id AND m_player_id = :m_player_id AND clock_hms = :clock_hms"
    #         )
    #         insert_stmt = text(
    #             "INSERT INTO public.match_goals (match_id, m_team_id, m_player_id, clock_hms) VALUES (:match_id, :m_team_id, :m_player_id, :clock_hms)"
    #         )
    #
    #         for g in payload.goals:
    #             try:
    #                 if not g.team_id or not g.team_id.strip():
    #                     raise ValueError("team_id must be a non-empty string")
    #                 m_team_id = g.team_id.strip()
    #                 m_player_id = parse_m_player_id(g.sid)
    #                 clock_hms = validate_timestamp_hms(g.timestamp)
    #                 params = {"match_id": str(match_id), "m_team_id": m_team_id, "m_player_id": m_player_id, "clock_hms": clock_hms}
    #                 exists_res = await db.execute(check_exists_stmt, params)
    #                 if exists_res.scalar():
    #                     skipped += 1
    #                     continue
    #                 await db.execute(insert_stmt, params)
    #                 inserted += 1
    #             except ValueError as ve:
    #                 problems.append({"team_id": g.team_id, "sid": g.sid, "timestamp": g.timestamp, "error_type": "validation_error", "error": str(ve)})
    #             except Exception as e:
    #                 problems.append({"team_id": g.team_id, "sid": g.sid, "timestamp": g.timestamp, "error_type": "db_or_unknown_error", "error": str(e)})
    # except HTTPException:
    #     raise
    # except Exception as txe:
    #     detail = safe_error_detail(txe, "ingesting match goals", "Failed to ingest goals")
    #     raise HTTPException(status_code=400, detail=detail)
    #
    # return {
    #     "match_id": str(match_id),
    #     "received": len(payload.goals),
    #     "inserted": inserted,
    #     "skipped_duplicates": skipped,
    #     "problems": problems,
    # }
