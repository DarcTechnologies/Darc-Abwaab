from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import UUID4
from typing import Literal, Dict, Any, Optional
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import text
import os
from datetime import datetime

from supabase import create_client, Client
from app.core.db import get_session as get_db

router = APIRouter(prefix="/heatmaps", tags=["heatmaps"])

# --- config from .env ---
SUPABASE_URL = os.getenv("SUPABASE_URL")
SUPABASE_KEY = os.getenv("SUPABASE_SERVICE_ROLE_KEY")
BUCKET = os.getenv("HEATMAPS_BUCKET", "match-heatmaps")

_SB: Client | None = None
_SB_INIT_ERROR: str | None = None


def _get_supabase() -> Client:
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
        raise HTTPException(status_code=500, detail=f"Failed to initialize Supabase client: {e}")

ALLOWED_TEAMS = {"A", "B"}

# ----------------- helpers -----------------

def _ensure_team(team: str) -> str:
    t = (team or "").strip().upper()
    if t not in ALLOWED_TEAMS:
        raise HTTPException(status_code=400, detail="team must be 'A' or 'B'")
    return t

async def _must_match(db: AsyncSession, match_id: UUID4):
    r = await db.execute(text("SELECT 1 FROM public.matches WHERE id = :mid"), {"mid": str(match_id)})
    if r.scalar() is None:
        raise HTTPException(status_code=404, detail="Match not found")

def _as_iso(ts: Any) -> Optional[str]:
    if isinstance(ts, datetime):
        return ts.isoformat()
    return str(ts) if ts is not None else None

def _public_url_or_none(bucket: str, path: str) -> Optional[str]:
    try:
        sb = _get_supabase()
        val = sb.storage.from_(bucket).get_public_url(path)  # supabase-py v2
        if isinstance(val, dict):
            return val.get("publicUrl") or val.get("public_url") or None
        if isinstance(val, str):
            return val
    except Exception:
        pass
    return None

def _signed_url_or_none(bucket: str, path: str, expires: int) -> Optional[str]:
    try:
        sb = _get_supabase()
        res = sb.storage.from_(bucket).create_signed_url(path, expires_in=expires)
        if isinstance(res, dict):
            return res.get("signed_url") or res.get("signedUrl")
        return res.get("signed_url") if hasattr(res, "get") else None
    except Exception:
        return None

def _format_player_row(row: Dict[str, Any], *, signed: bool, expires: int) -> Dict[str, Any]:
    storage_path = row["storage_path"]
    payload = {
        "id": str(row["id"]),
        "match_id": str(row["match_id"]),
        "team": row["m_team_id"],
        "m_player_id": row["m_player_id"],
        "c_player_id": str(row["c_player_id"]) if row.get("c_player_id") else None,
        "heatmap_type": row["heatmap_type"],
        "bucket": row["bucket_name"],
        "storage_path": storage_path,
        "created_at": _as_iso(row.get("created_at")),
    }
    if signed:
        url = _signed_url_or_none(row["bucket_name"], storage_path, expires)
        payload["url"] = url
        payload["url_type"] = "signed"
        payload["url_expires_in"] = expires
    else:
        url = _public_url_or_none(row["bucket_name"], storage_path)
        payload["url"] = url
        payload["url_type"] = "public" if url else "none"
    return payload

def _format_team_row(row: Dict[str, Any], *, signed: bool, expires: int) -> Dict[str, Any]:
    storage_path = row["storage_path"]
    payload = {
        "id": str(row["id"]),
        "match_id": str(row["match_id"]),
        "team": row["m_team_id"],
        "c_team_id": str(row["c_team_id"]) if row.get("c_team_id") else None,
        "heatmap_type": row["heatmap_type"],
        "bucket": row["bucket_name"],
        "storage_path": storage_path,
        "created_at": _as_iso(row.get("created_at")),
    }
    if signed:
        url = _signed_url_or_none(row["bucket_name"], storage_path, expires)
        payload["url"] = url
        payload["url_type"] = "signed"
        payload["url_expires_in"] = expires
    else:
        url = _public_url_or_none(row["bucket_name"], storage_path)
        payload["url"] = url
        payload["url_type"] = "public" if url else "none"
    return payload

# =========================================================
# 1) GET: Player POSSESSION — required: match_id, m_player_id
#    Infer team from mapping (JOIN ensures c_player_id is resolved).
#    If 0 mappings -> 409; if 2 teams -> 409 ask for team.
#    If exactly 1 -> use that team and fetch.
#    Optional override: team=A|B to skip inference.
# =========================================================
# =========================
# Player POSSESSION (match-level, no mapping required)
# =========================
@router.get("/player/possession")
async def get_player_possession(
    match_id: UUID4 = Query(..., description="Match ID"),
    m_player_id: int = Query(..., ge=0, description="Model player id (unique within match)"),
    signed: bool = Query(True),
    expires: int = Query(3600, ge=60, le=7*24*3600),
    db: AsyncSession = Depends(get_db),
):
    await _must_match(db, match_id)

    # LEFT JOIN: we’ll include c_player_id if mapping exists; otherwise None
    sql = text("""
        SELECT
          ph.id, ph.match_id, ph.m_team_id, ph.m_player_id,
          mpm.c_player_id,
          ph.heatmap_type, ph.bucket_name, ph.storage_path, ph.created_at
        FROM public.player_heatmaps ph
        LEFT JOIN public.match_player_mapping mpm
          ON mpm.match_id    = ph.match_id
         AND mpm.m_team_id   = ph.m_team_id
         AND mpm.m_player_id = ph.m_player_id
        WHERE ph.match_id = :mid
          AND ph.m_player_id = :pid
          AND ph.heatmap_type = 'possession'
        LIMIT 1
    """)
    row = (await db.execute(sql, {"mid": str(match_id), "pid": m_player_id})).mappings().first()
    if not row:
        raise HTTPException(status_code=404, detail="Player possession heatmap not found.")
    return _format_player_row(dict(row), signed=signed, expires=expires)


# =========================
# Player MOVEMENT (match-level, no mapping required)
# =========================
@router.get("/player/movement")
async def get_player_movement(
    match_id: UUID4 = Query(..., description="Match ID"),
    m_player_id: int = Query(..., ge=0, description="Model player id (unique within match)"),
    signed: bool = Query(True),
    expires: int = Query(3600, ge=60, le=7*24*3600),
    db: AsyncSession = Depends(get_db),
):
    await _must_match(db, match_id)

    sql = text("""
        SELECT
          ph.id, ph.match_id, ph.m_team_id, ph.m_player_id,
          mpm.c_player_id,
          ph.heatmap_type, ph.bucket_name, ph.storage_path, ph.created_at
        FROM public.player_heatmaps ph
        LEFT JOIN public.match_player_mapping mpm
          ON mpm.match_id    = ph.match_id
         AND mpm.m_team_id   = ph.m_team_id
         AND mpm.m_player_id = ph.m_player_id
        WHERE ph.match_id = :mid
          AND ph.m_player_id = :pid
          AND ph.heatmap_type = 'movement'
        LIMIT 1
    """)
    row = (await db.execute(sql, {"mid": str(match_id), "pid": m_player_id})).mappings().first()
    if not row:
        raise HTTPException(status_code=404, detail="Player movement heatmap not found.")
    return _format_player_row(dict(row), signed=signed, expires=expires)

# =========================================================
# 3) GET: Team POSSESSION — required: match_id, team
#    Uses JOIN to also return c_team_id from mapping.
# =========================================================
@router.get("/team/possession")
async def get_team_possession(
    match_id: UUID4 = Query(..., description="Match ID"),
    team: Literal["A", "B"] = Query(..., description="Model team 'A' or 'B'"),
    signed: bool = Query(True, description="Return signed URLs (for private buckets)"),
    expires: int = Query(3600, ge=60, le=7 * 24 * 3600, description="Signed URL TTL in seconds"),
    db: AsyncSession = Depends(get_db),
):
    await _must_match(db, match_id)
    team = _ensure_team(team)

    sql = text("""
        SELECT
            th.id, th.match_id, th.m_team_id,
            mtm.c_team_id,
            th.heatmap_type, th.bucket_name, th.storage_path, th.created_at
        FROM public.team_heatmaps th
        JOIN public.match_team_mapping mtm
          ON mtm.match_id  = th.match_id
         AND mtm.m_team_id = th.m_team_id
        WHERE th.match_id = :mid
          AND th.m_team_id = :tid
          AND th.heatmap_type = 'possession'
        LIMIT 1
    """)
    row = (await db.execute(sql, {"mid": str(match_id), "tid": team})).mappings().first()
    if not row:
        raise HTTPException(status_code=404, detail="Team possession heatmap not found for the mapped team.")
    return _format_team_row(dict(row), signed=signed, expires=expires)

# =========================================================
# 4) GET: All heatmaps for a real player (by c_player_id)
#    - Without match_id: returns ALL matches' heatmaps for that player
#    - With match_id: returns only that match's heatmaps for that player
#    Optional filters: heatmap_type, pagination, signed URLs
# =========================================================
@router.get("/player/by-cplayer")
async def get_player_heatmaps_by_cplayer(
    c_player_id: UUID4 = Query(..., description="Real (client) player UUID"),
    match_id: Optional[UUID4] = Query(None, description="If provided, restrict to this match"),
    heatmap_type: Optional[Literal["movement", "possession"]] = Query(None, description="Optional type filter"),
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
    signed: bool = Query(True, description="Return signed URLs (for private buckets)"),
    expires: int = Query(3600, ge=60, le=7 * 24 * 3600, description="Signed URL TTL in seconds"),
    db: AsyncSession = Depends(get_db),
):
    # If you want to 404 on invalid match_id upfront when match_id is supplied, uncomment:
    # if match_id is not None:
    #     await _must_match(db, match_id)

    sql = text("""
        SELECT
          ph.id,
          ph.match_id,
          ph.m_team_id,
          ph.m_player_id,
          mpm.c_player_id,
          ph.heatmap_type,
          ph.bucket_name,
          ph.storage_path,
          ph.created_at
        FROM public.player_heatmaps ph
        JOIN public.match_player_mapping mpm
          ON mpm.match_id    = ph.match_id
         AND mpm.m_team_id   = ph.m_team_id
         AND mpm.m_player_id = ph.m_player_id
        WHERE mpm.c_player_id = :cplayer
          AND (:mid IS NULL OR ph.match_id = :mid)
          AND (:hmt IS NULL OR ph.heatmap_type = :hmt)
        ORDER BY ph.created_at DESC
        LIMIT :lim OFFSET :off
    """)

    rows = (await db.execute(sql, {
        "cplayer": str(c_player_id),
        "mid": str(match_id) if match_id else None,
        "hmt": heatmap_type,
        "lim": limit,
        "off": offset,
    })).mappings().all()

    # If you want a friendly 404 when a specific match_id is requested and nothing is found:
    if match_id and not rows:
        raise HTTPException(status_code=404, detail="No heatmaps found for this player in the specified match.")

    return {
        "c_player_id": str(c_player_id),
        "match_id": str(match_id) if match_id else None,
        "heatmap_type": heatmap_type,
        "count": len(rows),
        "items": [_format_player_row(dict(r), signed=signed, expires=expires) for r in rows],
        "pagination": {"limit": limit, "offset": offset}
    }

