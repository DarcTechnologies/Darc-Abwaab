# app/routers/heatmaps_upload.py
from fastapi import APIRouter, Depends, HTTPException, Body
from pydantic import BaseModel, UUID4, Field
from typing import Dict, Literal
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError, IntegrityError, OperationalError
import os, uuid, asyncio, httpx
import logging

from supabase import create_client, Client
from app.core.db import get_session as get_db
from app.core.security import require_auth
from app.core.errors import safe_error_detail

# Try to import Supabase exceptions, fallback to generic Exception if not available
try:
    from supabase.exceptions import APIError, StorageException
except ImportError:
    # If specific exceptions don't exist, we'll catch generic Exception
    APIError = Exception
    StorageException = Exception

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/heatmaps", tags=["heatmaps"])


def _flat_player_path(db_type: str, match_id: UUID4, team: str, m_player_id: int, ext: str) -> str:
    folder = PLAYER_FOLDER[db_type]  # e.g., "Player-Possession" or "Player-Movement"
    return f"{folder}/{match_id}_{team}_{m_player_id}{ext}"

def _flat_team_path(db_type: str, match_id: UUID4, team: str, ext: str) -> str:
    folder = TEAM_FOLDER[db_type]  # e.g., "Team-Possession"
    return f"{folder}/{match_id}_{team}{ext}"


# --- config from .env ---
SUPABASE_URL = os.getenv("SUPABASE_URL")
SUPABASE_KEY = os.getenv("SUPABASE_SERVICE_ROLE_KEY")  # service role (server-side only)
BUCKET = os.getenv("HEATMAPS_BUCKET", "match-heatmaps")

_SB: Client | None = None
_SB_INIT_ERROR: str | None = None


def _get_supabase() -> Client:
    """Lazy-init Supabase client so backend can start even if Supabase is misconfigured."""
    global _SB, _SB_INIT_ERROR
    if _SB is not None:
        return _SB
    if _SB_INIT_ERROR is not None:
        raise HTTPException(status_code=500, detail=f"Supabase client init failed: {_SB_INIT_ERROR}")
    if not SUPABASE_URL or not SUPABASE_KEY:
        raise HTTPException(status_code=500, detail="SUPABASE_URL / SUPABASE_SERVICE_ROLE_KEY must be set")
    try:
        _SB = create_client(SUPABASE_URL, SUPABASE_KEY)
        return _SB
    except Exception as e:
        _SB_INIT_ERROR = str(e)
        logger.error(f"Failed to initialize Supabase client: {e}")
        raise HTTPException(status_code=500, detail=f"Failed to initialize Supabase client: {e}")

# Allowed content-types we accept from remote servers
ALLOWED_CT = {"image/png", "image/jpeg", "image/jpg", "image/webp"}

# Storage folder labels (Storage paths can be human-friendly & independent of DB literals)
PLAYER_FOLDER = {
    "possession": "Player-Possession",
    "movement":   "Player-Movement",
}
TEAM_FOLDER = {
    "possession": "Team-Possession",
}

# ---------- helpers ----------
def _ensure_team(t: str) -> str:
    """Validate and normalize team identifier."""
    if not t or not isinstance(t, str):
        raise HTTPException(status_code=400, detail="team must be a non-empty string")
    t = t.strip().upper()
    if t not in ("A", "B"):
        raise HTTPException(status_code=400, detail="team must be 'A' or 'B'")
    return t

def _ext_from_url(u: str) -> str:
    """Extract file extension from URL, defaulting to .png."""
    if not u or not isinstance(u, str):
        return ".png"
    u = u.lower()
    if ".png" in u: return ".png"
    if ".webp" in u: return ".webp"
    if ".jpg" in u or ".jpeg" in u: return ".jpg"
    return ".png"

async def _ensure_match(db: AsyncSession, match_id: UUID4):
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

async def _fetch_bytes(url: str, *, retries: int = 3, backoff: float = 0.7) -> tuple[bytes, str]:
    """
    Download an image with retries; return (bytes, content_type).
    Raises HTTPException on failure.
    Includes SSRF protection.
    """
    if not url or not isinstance(url, str):
        raise HTTPException(status_code=400, detail="Invalid URL provided")
    
    # SSRF Protection: Validate URL before fetching
    from app.core.ssrf_protection import validate_url
    try:
        url = validate_url(url)
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"URL validation error: {e}")
        raise HTTPException(status_code=400, detail="Invalid or unsafe URL")
    
    last_err = None
    async with httpx.AsyncClient(timeout=httpx.Timeout(30.0, connect=10.0), follow_redirects=True) as client:
        for attempt in range(1, retries + 1):
            try:
                resp = await client.get(url)
                resp.raise_for_status()
                
                # Validate content length (prevent memory issues)
                content_length = resp.headers.get("content-length")
                if content_length:
                    size_mb = int(content_length) / (1024 * 1024)
                    if size_mb > 10:  # 10MB limit
                        raise HTTPException(
                            status_code=413,
                            detail=f"Image too large: {size_mb:.2f}MB (max 10MB)"
                        )
                
                ct = resp.headers.get("content-type", "").split(";")[0].lower().strip()
                if ct not in ALLOWED_CT:
                    # some hosts miss content-type; default to png
                    logger.warning(f"Unknown content-type '{ct}' for {url}, defaulting to image/png")
                    ct = "image/png"
                
                # Validate image size after download
                if len(resp.content) > 10 * 1024 * 1024:  # 10MB
                    raise HTTPException(
                        status_code=413,
                        detail="Image too large (max 10MB)"
                    )
                
                return resp.content, ct
            except httpx.TimeoutException as e:
                last_err = e
                logger.warning(f"Timeout downloading {url} (attempt {attempt}/{retries}): {e}")
                if attempt < retries:
                    await asyncio.sleep(backoff * attempt)
                else:
                    raise HTTPException(
                        status_code=504,
                        detail=f"Timeout downloading image from {url} after {retries} attempts"
                    )
            except httpx.HTTPStatusError as e:
                last_err = e
                logger.error(f"HTTP error downloading {url}: {e.response.status_code}")
                raise HTTPException(
                    status_code=502,
                    detail=f"Failed to download image: HTTP {e.response.status_code}"
                )
            except httpx.RequestError as e:
                last_err = e
                logger.warning(f"Request error downloading {url} (attempt {attempt}/{retries}): {e}")
                if attempt < retries:
                    await asyncio.sleep(backoff * attempt)
                else:
                    raise HTTPException(
                        status_code=502,
                        detail=f"Failed to download image from {url}: {str(e)}"
                    )
            except HTTPException:
                raise
            except Exception as e:
                last_err = e
                logger.warning(f"Unexpected error downloading {url} (attempt {attempt}/{retries}): {e}")
                if attempt < retries:
                    await asyncio.sleep(backoff * attempt)
                else:
                    raise HTTPException(
                        status_code=502,
                        detail=f"Failed to download image from {url}: {str(e)}"
                    )
        
        # Should never reach here, but just in case
        raise HTTPException(
            status_code=502,
            detail=f"Failed to download image from {url} after {retries} attempts: {str(last_err)}"
        )


async def _upload_to_supabase(storage_path: str, file_bytes: bytes, content_type: str) -> None:
    """
    Upload file to Supabase Storage with proper error handling.
    Raises HTTPException on failure.
    """
    try:
        sb = _get_supabase()
        sb.storage.from_(BUCKET).upload(
            path=storage_path,
            file=file_bytes,
            file_options={
                "contentType": content_type,
                "upsert": "true",
                "cacheControl": "3600",
            },
        )
    except (StorageException, APIError) as e:
        # Handle Supabase-specific exceptions
        logger.error(f"Supabase error uploading {storage_path}: {e}")
        raise HTTPException(
            status_code=502,
            detail=f"Storage upload failed: {str(e)}"
        )
    except Exception as e:
        # Check if it's a Supabase-related error by examining the error message/type
        error_str = str(e).lower()
        if "supabase" in error_str or "storage" in error_str or "bucket" in error_str:
            logger.error(f"Supabase storage error uploading {storage_path}: {e}")
            raise HTTPException(
                status_code=502,
                detail=f"Storage upload failed: {str(e)}"
            )
        else:
            logger.error(f"Unexpected error uploading {storage_path} to Supabase: {e}")
            raise HTTPException(
                status_code=502,
                detail=f"Storage upload failed: {str(e)}"
            )


# =========================
# Schemas
# =========================
class PlayerHeatmapsPayload(BaseModel):
    match_id: UUID4
    team: Literal["A", "B"]
    # keys: model player ids (e.g., "1", "7", "10" or "P001" etc). We'll parse int from the digits.
    players: Dict[str, str] = Field(..., description="Map of model player id -> image URL")

class TeamHeatmapPayload(BaseModel):
    match_id: UUID4
    team: Literal["A", "B"]
    url: str

# =========================
# Player: POSSESSION  (DB heatmap_type = 'possession')
# =========================
@router.post("/player/possession")
async def ingest_player_possession(
    payload: PlayerHeatmapsPayload = Body(...),
    api_key: str = require_auth(),  # Require authentication
    db: AsyncSession = Depends(get_db)
):
    """
    Ingest player possession heatmaps for a match.
    Handles validation, download, storage upload, and database insertion with proper error handling.
    """
    try:
        # Validate input
        if not payload.players:
            raise HTTPException(status_code=400, detail="No players provided in payload")

        # Ensure match exists (with error handling)
        await _ensure_match(db, payload.match_id)
        team = _ensure_team(payload.team)
        saved = 0
        errors = []

        for key, url in payload.players.items():
            try:
                # Extract player ID from key (accept "7" or "P007" etc.)
                try:
                    digits = "".join(ch for ch in str(key) if ch.isdigit())
                    m_player_id = int(digits or "0")
                    if m_player_id <= 0:
                        raise ValueError("Player ID must be positive")
                except (ValueError, TypeError, AttributeError) as e:
                    errors.append(f"Bad player key {key!r}: {str(e)}")
                    logger.warning(f"Invalid player key {key!r}: {e}")
                    continue

                # 1) Download image
                try:
                    img, ct = await _fetch_bytes(url)
                except HTTPException:
                    raise  # Re-raise HTTP exceptions
                except Exception as e:
                    errors.append(f"Download failed for player {key} ({url}): {str(e)}")
                    logger.error(f"Download failed for player {key} ({url}): {e}")
                    continue

                # 2) Build storage path
                db_type = "possession"
                ext = _ext_from_url(url)
                storage_path = _flat_player_path(db_type, payload.match_id, team, m_player_id, ext)

                # 3) Upload to Supabase Storage
                try:
                    await _upload_to_supabase(storage_path, img, ct)
                except HTTPException:
                    raise  # Re-raise HTTP exceptions
                except Exception as e:
                    errors.append(f"Storage upload failed for player {key}: {str(e)}")
                    logger.error(f"Storage upload failed for player {key}: {e}")
                    continue

                # 4) Insert DB row
                try:
                    await db.execute(text("""
                        INSERT INTO public.player_heatmaps
                            (id, match_id, m_team_id, m_player_id, heatmap_type, bucket_name, storage_path, created_at)
                        VALUES
                            (gen_random_uuid(), :mid, :tid, :pid, :hmt, :bucket, :spath, now())
                        ON CONFLICT DO NOTHING
                    """), {
                        "mid": str(payload.match_id),
                        "tid": team,
                        "pid": m_player_id,
                        "hmt": db_type,
                        "bucket": BUCKET,
                        "spath": storage_path,
                    })
                    saved += 1
                except IntegrityError as e:
                    await db.rollback()
                    errors.append(f"DB integrity error for player {key}: {str(e)}")
                    logger.error(f"DB integrity error for player {key}: {e}")
                    continue
                except OperationalError as e:
                    await db.rollback()
                    logger.error(f"Database connection error: {e}")
                    raise HTTPException(
                        status_code=503,
                        detail="Database connection error. Please try again later."
                    )
                except SQLAlchemyError as e:
                    await db.rollback()
                    errors.append(f"DB error for player {key}: {str(e)}")
                    logger.error(f"DB error for player {key}: {e}")
                    continue

            except HTTPException:
                raise  # Re-raise HTTP exceptions from nested calls
            except Exception as e:
                errors.append(f"Unexpected error processing player {key}: {str(e)}")
                logger.error(f"Unexpected error processing player {key}: {e}", exc_info=True)
                continue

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

        response = {
            "match_id": str(payload.match_id),
            "heatmap_type": "possession",
            "saved": saved,
            "total": len(payload.players)
        }
        if errors:
            response["errors"] = errors
            response["partial_success"] = saved > 0

        return response

    except HTTPException:
        # Re-raise HTTP exceptions (validation errors, not found, etc.)
        raise
    except Exception as e:
        # Catch-all for any unexpected errors
        try:
            await db.rollback()
        except Exception as rollback_error:
            logger.error(f"Error during rollback: {rollback_error}")

        logger.error(f"Unexpected error in ingest_player_possession: {e}", exc_info=True)
        detail = safe_error_detail(e, "processing player possession heatmaps")
        raise HTTPException(status_code=500, detail=detail)

# =========================
# Player: MOVEMENT  (DB heatmap_type = 'movement')
# =========================
@router.post("/player/movement")
async def ingest_player_movement(
    payload: PlayerHeatmapsPayload = Body(...),
    api_key: str = require_auth(),  # Require authentication
    db: AsyncSession = Depends(get_db)
):
    """
    Ingest player movement heatmaps for a match.
    Handles validation, download, storage upload, and database insertion with proper error handling.
    """
    try:
        # Validate input
        if not payload.players:
            raise HTTPException(status_code=400, detail="No players provided in payload")

        # Ensure match exists (with error handling)
        await _ensure_match(db, payload.match_id)
        team = _ensure_team(payload.team)
        saved = 0
        errors = []

        for key, url in payload.players.items():
            try:
                # Extract player ID from key (accept "7" or "P007" etc.)
                try:
                    digits = "".join(ch for ch in str(key) if ch.isdigit())
                    m_player_id = int(digits or "0")
                    if m_player_id <= 0:
                        raise ValueError("Player ID must be positive")
                except (ValueError, TypeError, AttributeError) as e:
                    errors.append(f"Bad player key {key!r}: {str(e)}")
                    logger.warning(f"Invalid player key {key!r}: {e}")
                    continue

                # 1) Download image
                try:
                    img, ct = await _fetch_bytes(url)
                except HTTPException:
                    raise  # Re-raise HTTP exceptions
                except Exception as e:
                    errors.append(f"Download failed for player {key} ({url}): {str(e)}")
                    logger.error(f"Download failed for player {key} ({url}): {e}")
                    continue

                # 2) Build storage path
                db_type = "movement"
                ext = _ext_from_url(url)
                storage_path = _flat_player_path(db_type, payload.match_id, team, m_player_id, ext)

                # 3) Upload to Supabase Storage
                try:
                    await _upload_to_supabase(storage_path, img, ct)
                except HTTPException:
                    raise  # Re-raise HTTP exceptions
                except Exception as e:
                    errors.append(f"Storage upload failed for player {key}: {str(e)}")
                    logger.error(f"Storage upload failed for player {key}: {e}")
                    continue

                # 4) Insert DB row
                try:
                    await db.execute(text("""
                        INSERT INTO public.player_heatmaps
                            (id, match_id, m_team_id, m_player_id, heatmap_type, bucket_name, storage_path, created_at)
                        VALUES
                            (gen_random_uuid(), :mid, :tid, :pid, :hmt, :bucket, :spath, now())
                        ON CONFLICT DO NOTHING
                    """), {
                        "mid": str(payload.match_id),
                        "tid": team,
                        "pid": m_player_id,
                        "hmt": db_type,
                        "bucket": BUCKET,
                        "spath": storage_path,
                    })
                    saved += 1
                except IntegrityError as e:
                    await db.rollback()
                    errors.append(f"DB integrity error for player {key}: {str(e)}")
                    logger.error(f"DB integrity error for player {key}: {e}")
                    continue
                except OperationalError as e:
                    await db.rollback()
                    logger.error(f"Database connection error: {e}")
                    raise HTTPException(
                        status_code=503,
                        detail="Database connection error. Please try again later."
                    )
                except SQLAlchemyError as e:
                    await db.rollback()
                    errors.append(f"DB error for player {key}: {str(e)}")
                    logger.error(f"DB error for player {key}: {e}")
                    continue

            except HTTPException:
                raise  # Re-raise HTTP exceptions from nested calls
            except Exception as e:
                errors.append(f"Unexpected error processing player {key}: {str(e)}")
                logger.error(f"Unexpected error processing player {key}: {e}", exc_info=True)
                continue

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

        response = {
            "match_id": str(payload.match_id),
            "heatmap_type": "movement",
            "saved": saved,
            "total": len(payload.players)
        }
        if errors:
            response["errors"] = errors
            response["partial_success"] = saved > 0

        return response

    except HTTPException:
        # Re-raise HTTP exceptions (validation errors, not found, etc.)
        raise
    except Exception as e:
        # Catch-all for any unexpected errors
        try:
            await db.rollback()
        except Exception as rollback_error:
            logger.error(f"Error during rollback: {rollback_error}")

        logger.error(f"Unexpected error in ingest_player_movement: {e}", exc_info=True)
        detail = safe_error_detail(e, "processing player movement heatmaps")
        raise HTTPException(status_code=500, detail=detail)

# =========================
# Team: POSSESSION  (DB heatmap_type for team must also be 'possession')
# =========================
@router.post("/team/possession")
async def ingest_team_possession(
    payload: TeamHeatmapPayload = Body(...),
    api_key: str = require_auth(),  # Require authentication
    db: AsyncSession = Depends(get_db)
):
    """
    Ingest team possession heatmap for a match.
    Handles validation, download, storage upload, and database insertion with proper error handling.
    """
    try:
        # Validate input
        if not payload.url or not isinstance(payload.url, str):
            raise HTTPException(status_code=400, detail="Invalid URL provided")

        # Ensure match exists (with error handling)
        await _ensure_match(db, payload.match_id)
        team = _ensure_team(payload.team)

        # 1) Download image
        try:
            img, ct = await _fetch_bytes(payload.url)
        except HTTPException:
            raise  # Re-raise HTTP exceptions
        except Exception as e:
            logger.error(f"Download failed for team heatmap {payload.url}: {e}")
            raise HTTPException(
                status_code=502,
                detail=f"Download failed for {payload.url}: {str(e)}"
            )

        # 2) Build storage path
        db_type = "possession"
        ext = _ext_from_url(payload.url)
        storage_path = _flat_team_path(db_type, payload.match_id, team, ext)

        # 3) Upload to Supabase Storage
        try:
            await _upload_to_supabase(storage_path, img, ct)
        except HTTPException:
            raise  # Re-raise HTTP exceptions
        except Exception as e:
            logger.error(f"Storage upload failed for team heatmap: {e}")
            raise HTTPException(
                status_code=502,
                detail=f"Storage upload failed: {str(e)}"
            )

        # 4) Insert DB row
        try:
            res = await db.execute(text("""
                INSERT INTO public.team_heatmaps
                    (id, match_id, m_team_id, heatmap_type, bucket_name, storage_path, created_at)
                VALUES
                    (gen_random_uuid(), :mid, :tid, :hmt, :bucket, :spath, now())
                RETURNING id;
            """), {
                "mid": str(payload.match_id),
                "tid": team,
                "hmt": db_type,
                "bucket": BUCKET,
                "spath": storage_path,
            })
            row_id = res.scalar_one()
        except IntegrityError as e:
            await db.rollback()
            logger.error(f"DB integrity error inserting team heatmap: {e}")
            raise HTTPException(
                status_code=400,
                detail=f"Database integrity error: {str(e)}. This may indicate a constraint violation."
            )
        except OperationalError as e:
            await db.rollback()
            logger.error(f"Database connection error: {e}")
            raise HTTPException(
                status_code=503,
                detail="Database connection error. Please try again later."
            )
        except SQLAlchemyError as e:
            await db.rollback()
            logger.error(f"Database error inserting team heatmap: {e}")
            raise HTTPException(
                status_code=500,
                detail=f"Database error while inserting team heatmap: {str(e)}"
            )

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
            "id": str(row_id),
            "match_id": str(payload.match_id),
            "heatmap_type": db_type,
            "storage_path": storage_path,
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

        logger.error(f"Unexpected error in ingest_team_possession: {e}", exc_info=True)
        detail = safe_error_detail(e, "processing team possession heatmap")
        raise HTTPException(status_code=500, detail=detail)
