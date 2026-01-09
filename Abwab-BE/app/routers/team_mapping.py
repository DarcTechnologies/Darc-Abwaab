from fastapi import APIRouter, Depends, HTTPException, Body
from pydantic import UUID4, BaseModel
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError, IntegrityError, OperationalError
from app.core.db import get_session as get_db
from app.core.security import require_auth
from app.core.errors import handle_database_error, safe_error_detail
import logging

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/mapping", tags=["team-mapping"])


class TeamMappingPayload(BaseModel):
    match_id: UUID4
    m_team_id: str
    c_team_id: UUID4  # Real team (c_team_id from teams table)


# POST: Create/Update Team Mapping
@router.post("/team")
async def map_team_to_model(
    payload: TeamMappingPayload = Body(...),
    api_key: str = require_auth(),  # Require authentication
    db: AsyncSession = Depends(get_db)
):
    """
    Map a model team ID to a canonical team ID for a specific match.
    Handles validation, team stats checking, and database insertion with proper error handling.
    """
    try:
        # Validate input - m_team_id
        if not payload.m_team_id or not isinstance(payload.m_team_id, str):
            raise HTTPException(
                status_code=400,
                detail="m_team_id must be a non-empty string"
            )

        # Normalize and validate m_team_id
        mteam = payload.m_team_id.strip().upper()
        if mteam not in ("A", "B"):
            raise HTTPException(
                status_code=400,
                detail="m_team_id must be 'A' or 'B'; 'C' is not mappable."
            )

        # Validate c_team_id
        if not payload.c_team_id:
            raise HTTPException(
                status_code=400,
                detail="c_team_id is required"
            )

        # Check that the match exists and retrieve its home/away teams (with error handling)
        try:
            match_check = await db.execute(
                text("""
                    SELECT home_team_id, away_team_id 
                    FROM public.matches 
                    WHERE id = :mid
                """),
                {"mid": str(payload.match_id)}
            )
            match_row = match_check.fetchone()
            if not match_row:
                raise HTTPException(status_code=404, detail="Match not found")

            home_team_id = str(match_row[0]) if match_row[0] else None
            away_team_id = str(match_row[1]) if match_row[1] else None

            if not home_team_id or not away_team_id:
                raise HTTPException(
                    status_code=400,
                    detail="Match is missing home_team_id or away_team_id"
                )

        except HTTPException:
            raise
        except OperationalError as e:
            logger.error(f"Database connection error while checking match: {e}")
            raise HTTPException(
                status_code=503,
                detail="Database connection error. Please try again later."
            )
        except SQLAlchemyError as e:
            logger.error(f"Database error while checking match {payload.match_id}: {e}")
            raise HTTPException(
                status_code=500,
                detail=f"Database error while validating match: {str(e)}"
            )
        except Exception as e:
            logger.error(f"Unexpected error while checking match {payload.match_id}: {e}")
            raise HTTPException(
                status_code=500,
                detail=f"Unexpected error while validating match: {str(e)}"
            )

        # Validate that c_team_id belongs to the match (home or away)
        if str(payload.c_team_id) not in (home_team_id, away_team_id):
            raise HTTPException(
                status_code=400,
                detail=f"c_team_id must be one of the match's home or away team IDs. Expected: {home_team_id} or {away_team_id}, got: {payload.c_team_id}"
            )

        # Check if m_team_id exists in team_model_stats for this match
        try:
            stats_check = await db.execute(
                text("""
                    SELECT 1 
                    FROM public.team_model_stats
                    WHERE match_id = :mid
                      AND m_team_id = :mteam
                    LIMIT 1
                """),
                {
                    "mid": str(payload.match_id),
                    "mteam": mteam
                }
            )
            if stats_check.scalar() is None:
                raise HTTPException(
                    status_code=404,
                    detail=f"Team stats not found for m_team_id={mteam}, match_id={payload.match_id}. Team stats must exist in team_model_stats before mapping."
                )
        except HTTPException:
            raise
        except OperationalError as e:
            logger.error(f"Database connection error while checking team stats: {e}")
            raise HTTPException(
                status_code=503,
                detail="Database connection error. Please try again later."
            )
        except SQLAlchemyError as e:
            logger.error(f"Database error while checking team stats: {e}")
            raise HTTPException(
                status_code=500,
                detail=f"Database error while validating team stats: {str(e)}"
            )
        except Exception as e:
            logger.error(f"Unexpected error while checking team stats: {e}")
            raise HTTPException(
                status_code=500,
                detail=f"Unexpected error while validating team stats: {str(e)}"
            )

        # Insert mapping (use normalized mteam)
        try:
            await db.execute(
                text("""
                    INSERT INTO public.match_team_mapping (match_id, m_team_id, c_team_id)
                    VALUES (:mid, :mteam, :cteam)
                    ON CONFLICT (match_id, m_team_id)
                    DO UPDATE SET c_team_id = EXCLUDED.c_team_id
                """),
                {"mid": str(payload.match_id), "mteam": mteam, "cteam": str(payload.c_team_id)}
            )

        except IntegrityError as e:
            await db.rollback()
            raise handle_database_error(e, "mapping team", "mapping team")
        except OperationalError as e:
            await db.rollback()
            raise handle_database_error(e, "mapping team", "mapping team")
        except SQLAlchemyError as e:
            await db.rollback()
            raise handle_database_error(e, "mapping team", "mapping team")

        # Commit transaction
        try:
            await db.commit()
        except Exception as e:
            await db.rollback()
            logger.error(f"Failed to commit transaction: {e}")
            raise HTTPException(
                status_code=500,
                detail=f"Failed to commit transaction: {str(e)}"
            )

        return {
            "status": "ok",
            "message": f"Team '{mteam}' mapped successfully to {payload.c_team_id}",
            "match_id": str(payload.match_id),
            "m_team_id": mteam,
            "c_team_id": str(payload.c_team_id),
        }

    except HTTPException:
        # Re-raise HTTP exceptions (validation errors, not found, etc.)
        raise
    except Exception as e:
        # Catch-all for any unexpected errors
        try:
            await db.rollback()
        except Exception as rollback_error:
            logger.error(f"Error during rollback: {rollback_error}")

        logger.error(f"Unexpected error in map_team_to_model: {e}", exc_info=True)
        detail = safe_error_detail(e, "mapping team")
        raise HTTPException(status_code=500, detail=detail)
