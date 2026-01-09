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

router = APIRouter(prefix="/mapping", tags=["player-mapping"])

class PlayerMappingPayload(BaseModel):
    match_id: UUID4
    m_team_id: str
    m_player_id: int
    c_player_id: UUID4  # Real player (c_player_id from players table)

@router.post("/player")
async def map_player_to_model(
    payload: PlayerMappingPayload = Body(...),
    api_key: str = require_auth(),  # Require authentication
    db: AsyncSession = Depends(get_db)
):
    """
    Map a model player ID to a canonical player ID for a specific match.
    Handles validation, duplicate checking, and database insertion/update with proper error handling.
    """
    try:
        # Validate input
        if payload.m_player_id is None or payload.m_player_id < 0:
            raise HTTPException(
                status_code=400,
                detail="m_player_id must be a non-negative integer"
            )

        # Ensure match exists (with error handling)
        try:
            r = await db.execute(
                text("SELECT 1 FROM public.matches WHERE id = :mid"),
                {"mid": str(payload.match_id)}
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

        # Normalize & validate m_team_id (allow A, B, C)
        if not payload.m_team_id or not isinstance(payload.m_team_id, str):
            raise HTTPException(
                status_code=400,
                detail="m_team_id must be a non-empty string"
            )

        mteam = payload.m_team_id.strip().upper()
        if mteam not in ("A", "B", "C"):
            raise HTTPException(
                status_code=400,
                detail="m_team_id must be one of 'A', 'B', or 'C'."
            )

        # Validate c_player_id (should be a valid UUID)
        if not payload.c_player_id:
            raise HTTPException(
                status_code=400,
                detail="c_player_id is required"
            )

        # Check if m_player_id exists in player_model_stats for this match and team
        try:
            stats_check = await db.execute(
                text("""
                    SELECT 1 
                    FROM public.player_model_stats
                    WHERE match_id = :mid
                      AND m_team_id = :mteam
                      AND m_player_id = :mplayer
                    LIMIT 1
                """),
                {
                    "mid": str(payload.match_id),
                    "mteam": mteam,
                    "mplayer": int(payload.m_player_id)
                }
            )
            if stats_check.scalar() is None:
                raise HTTPException(
                    status_code=404,
                    detail=f"Player stats not found for m_player_id={payload.m_player_id}, m_team_id={mteam}, match_id={payload.match_id}. Player stats must exist in player_model_stats before mapping."
                )
        except HTTPException:
            raise
        except OperationalError as e:
            logger.error(f"Database connection error while checking player stats: {e}")
            raise HTTPException(
                status_code=503,
                detail="Database connection error. Please try again later."
            )
        except SQLAlchemyError as e:
            logger.error(f"Database error while checking player stats: {e}")
            raise HTTPException(
                status_code=500,
                detail=f"Database error while validating player stats: {str(e)}"
            )
        except Exception as e:
            logger.error(f"Unexpected error while checking player stats: {e}")
            raise HTTPException(
                status_code=500,
                detail=f"Unexpected error while validating player stats: {str(e)}"
            )

        # Prepare parameters
        params = {
            "mid": str(payload.match_id),
            "mteam": mteam,
            "mplayer": int(payload.m_player_id),
            "cplayer": str(payload.c_player_id),
        }

        # First try to UPDATE existing mapping for this fragment
        try:
            res = await db.execute(
                text("""
                    UPDATE public.match_player_mapping
                       SET c_player_id = :cplayer,
                           timestamp   = now()
                     WHERE match_id    = :mid
                       AND m_team_id   = :mteam
                       AND m_player_id = :mplayer
                """),
                params
            )

            # If nothing updated, INSERT a new mapping row
            if res.rowcount == 0:
                await db.execute(
                    text("""
                        INSERT INTO public.match_player_mapping
                            (match_id, m_team_id, m_player_id, c_player_id, timestamp)
                        VALUES
                            (:mid, :mteam, :mplayer, :cplayer, now())
                    """),
                    params
                )

        except IntegrityError as e:
            await db.rollback()
            raise handle_database_error(e, "mapping player", "mapping player")
        except OperationalError as e:
            await db.rollback()
            raise handle_database_error(e, "mapping player", "mapping player")
        except SQLAlchemyError as e:
            await db.rollback()
            raise handle_database_error(e, "mapping player", "mapping player")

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
            "message": "Player mapped successfully",
            "match_id": str(payload.match_id),
            "m_team_id": mteam,
            "m_player_id": payload.m_player_id,
            "c_player_id": str(payload.c_player_id),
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

        logger.error(f"Unexpected error in map_player_to_model: {e}", exc_info=True)
        detail = safe_error_detail(e, "mapping player")
        raise HTTPException(status_code=500, detail=detail)
