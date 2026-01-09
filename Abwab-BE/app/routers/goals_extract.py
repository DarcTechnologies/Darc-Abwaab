# app/routers/goals_extract.py

from typing import List, Dict, Any
from uuid import UUID
from datetime import time

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import text

from app.core.db import get_session
from app.core.security import require_auth
from app.core.errors import safe_error_detail
from app.utils.video_clipper import clip_around_timestamp

router = APIRouter(prefix="/goals", tags=["goals"])


def ensure_hms_string(clock_value) -> str:
    """
    Accepts either:
      - text/varchar "HH:MM:SS"
      - TIME column (datetime.time)
    Returns a clean "HH:MM:SS" string for ffmpeg.
    """
    if isinstance(clock_value, time):
        return clock_value.strftime("%H:%M:%S")
    return str(clock_value).strip()


def build_clip_output_path(match_id: UUID, clock_hms: str) -> str:
    safe_ts = clock_hms.replace(":", "-")
    return f"/tmp/{match_id}_{safe_ts}.mp4"


async def upload_clip_and_get_url(local_path: str, match_id: UUID, clock_hms: str) -> str:
    """
    Placeholder: upload the generated clip to GCP or Supabase and return a public URL.

    Implement this with your storage of choice:
      - GCP: google-cloud-storage
      - Supabase: supabase-py or signed URL API

    For now, we just return the local path (for testing).
    """
    # TODO: implement real upload logic here.
    return local_path


@router.post("/extract/{match_id}")
async def extract_goal_clips(
    match_id: UUID,
    api_key: str = require_auth(),  # Require authentication
    db: AsyncSession = Depends(get_session),
):
    """
    Extract goal highlight clips for a match:

      1) Read goal timestamps from public.match_goals.
      2) Get match recording URL from public.matches.recording_path (or another column).
      3) For each goal, clip 20 seconds (10s before + 10s after) around the clock_hms.
      4) Upload each clip to cloud storage.
      5) Optionally store metadata in public.match_goal_clips.
    """

    # 1) Fetch goals for this match
    rows = await db.execute(
        text(
            """
            SELECT id, match_id, m_team_id, m_player_id, clock_hms
            FROM public.match_goals
            WHERE match_id = :match_id
            ORDER BY clock_hms
            """
        ),
        {"match_id": str(match_id)},
    )
    goals: List[Dict[str, Any]] = [dict(row) for row in rows.mappings().all()]

    if not goals:
        raise HTTPException(status_code=404, detail="No goals found for this match")

    # 2) Get source video URL/path from matches table
    #    Your schema has 'recording_path text' – we’ll use that.
    video_row = await db.execute(
        text(
            """
            SELECT recording_path
            FROM public.matches
            WHERE id = :match_id
            """
        ),
        {"match_id": str(match_id)},
    )
    recording_path = video_row.scalar()

    # We assume recording_path is an HTTP/HTTPS URL or a path ffmpeg can read.
    if not recording_path:
        raise HTTPException(status_code=400, detail="No recording_path found for this match")

    video_input = recording_path  # ffmpeg will stream from this

    results: List[Dict[str, Any]] = []

    # 3) Loop through goals and extract each highlight
    for g in goals:
        try:
            clock_hms_str = ensure_hms_string(g["clock_hms"])
            out_file = build_clip_output_path(match_id, clock_hms_str)

            # Clip 20 seconds (10 before + 10 after)
            clip_around_timestamp(
                input_path=video_input,
                timestamp=clock_hms_str,
                duration=20,
                output_path=out_file,
            )

            # Upload to your storage (GCP/Supabase) and get final URL
            clip_url = await upload_clip_and_get_url(out_file, match_id, clock_hms_str)

            # Optional: store in a match_goal_clips table
            # (assuming you created it; if not, comment this block out)
            await db.execute(
                text(
                    """
                    INSERT INTO public.match_goal_clips
                        (goal_id, clip_url)
                    VALUES
                        (:goal_id, :clip_url)
                    """
                ),
                {
                    "goal_id": str(g["id"]),
                    "clip_url": clip_url,
                },
            )

            results.append(
                {
                    "goal_id": str(g["id"]),
                    "match_id": str(g["match_id"]),
                    "m_team_id": g["m_team_id"],
                    "m_player_id": g["m_player_id"],
                    "clock_hms": clock_hms_str,
                    "clip_url": clip_url,
                }
            )
        except Exception as e:
            # You could collect per-goal errors instead of exploding the whole request
            detail = safe_error_detail(e, f"processing goal at {g['clock_hms']}", "Failed to process goal")
            raise HTTPException(status_code=500, detail=detail)

    await db.commit()

    return {
        "match_id": str(match_id),
        "clips_generated": len(results),
        "clips": results,
    }
