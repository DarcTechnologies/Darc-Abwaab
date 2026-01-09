# app/routers/player_model_stats.py
from fastapi import APIRouter, Depends, HTTPException, Body, Query, Request
from pydantic import BaseModel, Field, conint, constr, UUID4
from typing import List, Optional
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError, IntegrityError, OperationalError
from app.core.db import get_session as get_db
from app.core.security import require_auth
from app.core.middleware import limiter
from app.core.errors import handle_database_error, safe_error_detail
import logging

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/ingest", tags=["player-model-stats"])


class PlayerStatIn(BaseModel):
    m_team_id: constr(strip_whitespace=True, min_length=1, max_length=1)
    m_player_id: conint(ge=0, le=32767)
    shooting: Optional[int] = None
    blocking: Optional[int] = None
    goal_count: Optional[int] = None
    possession_percent: Optional[float] = Field(None)
    passes: Optional[int] = None

    class Config:
        extra = "ignore"


class PlayerStatsPayload(BaseModel):
    match_id: UUID4
    players: List[PlayerStatIn]

    class Config:
        extra = "ignore"


async def ensure_match(db: AsyncSession, match_id: UUID4):
    """Ensure match exists in database. Raises HTTPException if not found or on DB error."""
    try:
        r = await db.execute(
            text("SELECT 1 FROM public.matches WHERE id = :mid"),
            {"mid": str(match_id)}
        )
        if r.scalar() is None:
            raise HTTPException(status_code=404, detail="Match not found")
    except HTTPException:
        raise
    except OperationalError as e:
        logger.error(f"Database connection error while checking match: {e}")
        raise HTTPException(
            status_code=503,
            detail="Database connection error. Please try again later."
        )
    except SQLAlchemyError as e:
        logger.error(f"Database error while checking match {match_id}: {e}")
        raise HTTPException(
            status_code=500,
            detail=f"Database error while validating match: {str(e)}"
        )
    except Exception as e:
        logger.error(f"Unexpected error while checking match {match_id}: {e}")
        raise HTTPException(
            status_code=500,
            detail=f"Unexpected error while validating match: {str(e)}"
        )


async def ensure_player_stats_index(db: AsyncSession):
    """Ensure unique index exists. Logs warning on failure but doesn't fail the request."""
    try:
        await db.execute(text(""" 
            CREATE UNIQUE INDEX IF NOT EXISTS uq_player_model_stats_triplet_idx
            ON public.player_model_stats (match_id, m_team_id, m_player_id);
        """))
    except OperationalError as e:
        logger.warning(f"Database connection error while creating index: {e}")
        # Don't fail the request, index might already exist or be created by another process
    except SQLAlchemyError as e:
        logger.warning(f"Database error while creating index (may already exist): {e}")
        # Don't fail the request, index might already exist
    except Exception as e:
        logger.warning(f"Unexpected error while creating index: {e}")
        # Don't fail the request, continue with operation


async def get_existing_keys(db: AsyncSession, match_id: UUID4):
    """
    Returns a set of (team, player_id) that already exist in DB for this match.
    Raises HTTPException on database errors.
    """
    try:
        res = await db.execute(
            text("""
                SELECT m_team_id, m_player_id
                FROM public.player_model_stats
                WHERE match_id = :mid
            """),
            {"mid": str(match_id)}
        )
        rows = res.fetchall()
        # Safely convert to set, handling potential None or invalid values
        existing = set()
        for row in rows:
            try:
                team_id = str(row[0]).upper().strip() if row[0] else None
                player_id = int(row[1]) if row[1] is not None else None
                if team_id and player_id is not None:
                    existing.add((team_id, player_id))
            except (ValueError, TypeError, AttributeError) as e:
                logger.warning(f"Invalid row data in existing_keys: {row}, error: {e}")
                continue
        return existing
    except OperationalError as e:
        logger.error(f"Database connection error while fetching existing keys: {e}")
        raise HTTPException(
            status_code=503,
            detail="Database connection error. Please try again later."
        )
    except SQLAlchemyError as e:
        logger.error(f"Database error while fetching existing keys for match {match_id}: {e}")
        raise HTTPException(
            status_code=500,
            detail=f"Database error while checking existing player stats: {str(e)}"
        )
    except Exception as e:
        logger.error(f"Unexpected error while fetching existing keys for match {match_id}: {e}")
        raise HTTPException(
            status_code=500,
            detail=f"Unexpected error while checking existing player stats: {str(e)}"
        )


@router.post("/player-model-stats")
async def ingest_player_model_stats(
    request: Request,  # Required for limiter
    payload: PlayerStatsPayload = Body(...),
    upsert: bool = Query(True, description="Update on conflict if row exists"),
    api_key: str = require_auth(),  # Require authentication
    db: AsyncSession = Depends(get_db),
):
    # Rate limiting (applied via middleware, but can also use decorator)
    # Limiter is configured globally in middleware
    """
    Ingest player model stats for a match.
    Handles validation, duplicate checking, and database insertion with proper error handling.
    """
    try:
        # Validate input
        if not payload.players:
            raise HTTPException(status_code=400, detail="No players provided")

        # Ensure match exists (with error handling)
        await ensure_match(db, payload.match_id)
        
        # Ensure index exists (non-blocking, logs warnings on failure)
        await ensure_player_stats_index(db)

        # CHECK DUPLICATES IN DB (with error handling)
        existing_keys = await get_existing_keys(db, payload.match_id)
        duplicates = []

        # Validate and check for duplicates
        for p in payload.players:
            try:
                t = p.m_team_id.upper().strip()
                player_id = int(p.m_player_id)
                key = (t, player_id)
                if key in existing_keys:
                    duplicates.append({"m_team_id": t, "m_player_id": player_id})
            except (ValueError, TypeError, AttributeError) as e:
                logger.error(f"Invalid player data: {p}, error: {e}")
                raise HTTPException(
                    status_code=400,
                    detail=f"Invalid player data: m_team_id={p.m_team_id!r}, m_player_id={p.m_player_id!r}, error: {str(e)}"
                )

        if duplicates:
            raise HTTPException(
                status_code=400,
                detail={
                    "message": "Duplicate player stats found for this match in DB",
                    "duplicates": duplicates,
                },
            )

        # BUILD ROWS with validation
        rows = []
        for p in payload.players:
            try:
                t = p.m_team_id.upper().strip()
                if t not in ("A", "B", "C"):
                    raise HTTPException(
                        status_code=400,
                        detail=f"m_team_id must be 'A', 'B' or 'C', got {p.m_team_id!r}"
                    )

                player_id = int(p.m_player_id)
                
                rows.append({
                    "match_id": str(payload.match_id),
                    "m_team_id": t,
                    "m_player_id": player_id,
                    "shooting": p.shooting,
                    "blocking": p.blocking,
                    "goal_count": None, 
                    "percent_possesion": p.possession_percent,
                    "passes": p.passes,
                })
            except (ValueError, TypeError) as e:
                logger.error(f"Error processing player data: {p}, error: {e}")
                raise HTTPException(
                    status_code=400,
                    detail=f"Invalid player data: {str(e)}"
                )

        if not rows:
            raise HTTPException(
                status_code=400,
                detail="No valid player rows to insert after validation"
            )

        # Build SQL with upsert clause
        upsert_clause = (
            "ON CONFLICT (match_id, m_team_id, m_player_id) DO UPDATE SET "
            "shooting = EXCLUDED.shooting, "
            "blocking = EXCLUDED.blocking, "
            "goal_count = EXCLUDED.goal_count, "
            "percent_possesion = EXCLUDED.percent_possesion, "
            "passes = EXCLUDED.passes"
            if upsert else ""
        )

        sql = text(f"""
            INSERT INTO public.player_model_stats
                (match_id, m_team_id, m_player_id, shooting, blocking, goal_count, percent_possesion, passes, created_at)
            VALUES
                (:match_id, :m_team_id, :m_player_id, :shooting, :blocking, :goal_count, :percent_possesion, :passes, now())
            {upsert_clause}
        """)

        # Execute insert with error handling
        try:
            await db.execute(sql, rows)
            await db.commit()
        except IntegrityError as e:
            await db.rollback()
            raise handle_database_error(e, "inserting player stats", "inserting player stats")
        except OperationalError as e:
            await db.rollback()
            raise handle_database_error(e, "inserting player stats", "inserting player stats")
        except SQLAlchemyError as e:
            await db.rollback()
            raise handle_database_error(e, "inserting player stats", "inserting player stats")

        return {"match_id": str(payload.match_id), "inserted": len(rows), "upsert": upsert}

    except HTTPException:
        # Re-raise HTTP exceptions (validation errors, not found, etc.)
        raise
    except Exception as e:
        # Catch-all for any unexpected errors
        try:
            await db.rollback()
        except Exception as rollback_error:
            logger.error(f"Error during rollback: {rollback_error}")
        
        logger.error(f"Unexpected error in ingest_player_model_stats: {e}", exc_info=True)
        detail = safe_error_detail(e, "processing player stats")
        raise HTTPException(status_code=500, detail=detail)
