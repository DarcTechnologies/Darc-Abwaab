import json
import logging
from fastapi import APIRouter, Depends, HTTPException, Body
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import text
from uuid import UUID

from app.core.db import get_session
from app.core.security import require_auth
from app.core.errors import safe_error_detail
from app.schemas.events import MatchEventsPayload

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/ingest", tags=["events"])

@router.post("/events")
async def ingest_match_events(
    payload: MatchEventsPayload,
    api_key: str = require_auth(),
    db: AsyncSession = Depends(get_session),
):
    """
    Ingest granular match events (passes, shots, etc.).
    Uses a bulk approach to populate the event_timestamps table.
    """
    match_id: UUID = payload.match_id

    if not payload.events:
        return {
            "match_id": str(match_id),
            "received": 0,
            "inserted": 0
        }

    try:
        # 1. Ensure match exists
        match_check = await db.execute(
            text("SELECT 1 FROM public.matches WHERE id = :mid"),
            {"mid": str(match_id)}
        )
        if not match_check.scalar():
            raise HTTPException(status_code=404, detail="Match not found")

        # 2. Build rows for insertion
        event_rows = []
        for ev in payload.events:
            event_rows.append({
                "match_id": str(match_id),
                "event_type": ev.event_type,
                "m_player_id": ev.m_player_id,
                "m_team_id": ev.m_team_id,
                "clock_hms": ev.clock_hms,
                "details": json.dumps(ev.details)
            })

        # 3. Bulk Insert
        # We don't do complex duplicate checking here to keep it fast, 
        # but we could add a UNIQUE constraint on the table if needed.
        sql = text("""
            INSERT INTO public.event_timestamps 
            (match_id, event_type, m_player_id, m_team_id, clock_hms, details)
            VALUES (:match_id, :event_type, :m_player_id, :m_team_id, :clock_hms, :details)
        """)
        
        await db.execute(sql, event_rows)
        await db.commit()

        return {
            "match_id": str(match_id),
            "received": len(payload.events),
            "inserted": len(event_rows)
        }

    except HTTPException:
        raise
    except Exception as e:
        await db.rollback()
        logger.error(f"Event ingestion failed for match {match_id}: {e}")
        detail = safe_error_detail(e, "ingesting match events")
        raise HTTPException(status_code=500, detail=detail)
