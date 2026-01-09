from fastapi import APIRouter, Depends, HTTPException, Body, Query
from pydantic import BaseModel, Field, constr, UUID4
from typing import List, Optional, Set
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError, IntegrityError, OperationalError
from app.core.db import get_session as get_db
from app.core.security import require_auth
from app.core.errors import handle_database_error, safe_error_detail
import logging

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/ingest", tags=["team-model-stats"])


# ---------- Input Models ----------
class TeamStatIn(BaseModel):
    m_team_id: constr(strip_whitespace=True, min_length=1, max_length=1)
    goals: Optional[int] = None
    blocks: Optional[int] = None
    shots: Optional[int] = None
    passes: Optional[int] = None
    possession_percentage: Optional[float] = Field(None)

    class Config:
        extra = "ignore"


class TeamStatsPayload(BaseModel):
    match_id: UUID4
    teams: List[TeamStatIn]

    class Config:
        extra = "ignore"


# ---------- Helpers ----------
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


async def ensure_team_stats_index(db: AsyncSession):
    """Ensure unique index exists. Logs warning on failure but doesn't fail the request."""
    try:
        await db.execute(text("""
            CREATE UNIQUE INDEX IF NOT EXISTS uq_team_model_stats_match_team_idx
            ON public.team_model_stats (match_id, m_team_id);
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


async def get_existing_team_ids(db: AsyncSession, match_id: UUID4) -> Set[str]:
    """
    Return set of m_team_id values that already exist for this match.
    Raises HTTPException on database errors.
    """
    try:
        res = await db.execute(
            text("""
                SELECT m_team_id
                FROM public.team_model_stats
                WHERE match_id = :mid
            """),
            {"mid": str(match_id)},
        )
        rows = res.fetchall()
        # Safely normalize to uppercase, handling potential None or invalid values
        existing = set()
        for row in rows:
            try:
                team_id = str(row[0]).upper().strip() if row[0] else None
                if team_id:
                    existing.add(team_id)
            except (ValueError, TypeError, AttributeError) as e:
                logger.warning(f"Invalid row data in existing_team_ids: {row}, error: {e}")
                continue
        return existing
    except OperationalError as e:
        logger.error(f"Database connection error while fetching existing team IDs: {e}")
        raise HTTPException(
            status_code=503,
            detail="Database connection error. Please try again later."
        )
    except SQLAlchemyError as e:
        logger.error(f"Database error while fetching existing team IDs for match {match_id}: {e}")
        raise HTTPException(
            status_code=500,
            detail=f"Database error while checking existing team stats: {str(e)}"
        )
    except Exception as e:
        logger.error(f"Unexpected error while fetching existing team IDs for match {match_id}: {e}")
        raise HTTPException(
            status_code=500,
            detail=f"Unexpected error while checking existing team stats: {str(e)}"
        )


# ---------- Endpoint ----------
@router.post("/team-model-stats")
async def ingest_team_model_stats(
    payload: TeamStatsPayload = Body(...),
    upsert: bool = Query(True, description="Update on conflict if row exists"),
    api_key: str = require_auth(),  # Require authentication
    db: AsyncSession = Depends(get_db),
):
    """
    Ingest team model stats for a match.
    Handles validation, duplicate checking, and database insertion with proper error handling.
    """
    try:
        # Validate input
        if not payload.teams:
            raise HTTPException(status_code=400, detail="No team stats provided")

        # Ensure match exists (with error handling)
        await ensure_match(db, payload.match_id)
        
        # Ensure index exists (non-blocking, logs warnings on failure)
        await ensure_team_stats_index(db)

        # 1️⃣ Check for existing team stats for this match (with error handling)
        existing_team_ids = await get_existing_team_ids(db, payload.match_id)
        duplicate_teams = []

        # Validate and check for duplicates
        for t in payload.teams:
            try:
                team = t.m_team_id.upper().strip()
                if team in existing_team_ids:
                    duplicate_teams.append(team)
            except (ValueError, TypeError, AttributeError) as e:
                logger.error(f"Invalid team data: {t}, error: {e}")
                raise HTTPException(
                    status_code=400,
                    detail=f"Invalid team data: m_team_id={t.m_team_id!r}, error: {str(e)}"
                )

        if duplicate_teams:
            # If ANY team already has stats for this match, reject the whole request
            raise HTTPException(
                status_code=400,
                detail={
                    "message": "Team stats already exist for this match for one or more m_team_id values",
                    "duplicates": sorted(set(duplicate_teams)),
                },
            )

        # 2️⃣ Build rows for insert with validation
        rows = []
        for t in payload.teams:
            try:
                team = t.m_team_id.upper().strip()
                if team not in ("A", "B", "C"):
                    raise HTTPException(
                        status_code=400,
                        detail=f"Invalid m_team_id: {t.m_team_id!r}, expected 'A', 'B' or 'C'",
                    )
                rows.append({
                    "match_id": str(payload.match_id),
                    "m_team_id": team,
                    "goals": None,  # Force NULL to suppress goal storage
                    "blocks": t.blocks,
                    "shots": t.shots,
                    "passes": t.passes,
                    "possession_percentage": t.possession_percentage,
                })
            except (ValueError, TypeError) as e:
                logger.error(f"Error processing team data: {t}, error: {e}")
                raise HTTPException(
                    status_code=400,
                    detail=f"Invalid team data: {str(e)}"
                )

        if not rows:
            raise HTTPException(
                status_code=400,
                detail="No valid team rows to insert after validation"
            )

        # 3️⃣ Upsert clause (same behavior as before)
        upsert_clause = (
            "ON CONFLICT (match_id, m_team_id) DO UPDATE SET "
            "goals = EXCLUDED.goals, "
            "blocks = EXCLUDED.blocks, "
            "shots = EXCLUDED.shots, "
            "passes = EXCLUDED.passes, "
            "possession_percentage = EXCLUDED.possession_percentage"
            if upsert else ""
        )

        sql = text(f"""
            INSERT INTO public.team_model_stats
                (id, match_id, m_team_id, goals, blocks, shots, passes, possession_percentage, created_at)
            VALUES
                (gen_random_uuid(), :match_id, :m_team_id, :goals, :blocks, :shots, :passes, :possession_percentage, now())
            {upsert_clause}
        """)

        # Execute insert with error handling
        try:
            await db.execute(sql, rows)
            await db.commit()
        except IntegrityError as e:
            await db.rollback()
            raise handle_database_error(e, "inserting team stats", "inserting team stats")
        except OperationalError as e:
            await db.rollback()
            raise handle_database_error(e, "inserting team stats", "inserting team stats")
        except SQLAlchemyError as e:
            await db.rollback()
            raise handle_database_error(e, "inserting team stats", "inserting team stats")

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
        
        logger.error(f"Unexpected error in ingest_team_model_stats: {e}", exc_info=True)
        detail = safe_error_detail(e, "processing team stats")
        raise HTTPException(status_code=500, detail=detail)
