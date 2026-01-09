from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import text
from typing import List, Dict, Any
from uuid import UUID
from app.core.db import get_session as get_db
from app.core.storage import storage_client

router = APIRouter(prefix="/matches", tags=["matches"])

@router.get("", response_model=Dict[str, List[Dict[str, Any]]])
async def get_matches(db: AsyncSession = Depends(get_db)):
    """
    Get all matches with their details and a signed URL for the video.
    """
    try:
        # Fetch matches from the database
        # The 'name' column does not exist. Using team names instead.
        query = text("SELECT id, home_team_name, away_team_name, created_at FROM public.matches ORDER BY created_at DESC")
        result = await db.execute(query)
        rows = result.mappings().all()

        matches_data = []
        for row in rows:
            match_dict = dict(row)
            match_id = str(match_dict["id"])
            
            # Generate signed URL
            # Assuming video path convention: matches/{match_id}.mp4
            video_path = f"matches/{match_id}.mp4"
            signed_url = storage_client.generate_signed_url(video_path)
            
            match_dict["video_signed_url"] = signed_url
            
            # Ensure UUIDs/datetimes are serialized correctly if needed
            if "created_at" in match_dict and match_dict["created_at"]:
                 match_dict["created_at"] = match_dict["created_at"].isoformat()
            match_dict["id"] = match_id

            matches_data.append(match_dict)

        return {"matches": matches_data}

    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Failed to fetch matches: {str(e)}")

@router.get("/{match_id}/video-url", response_model=Dict[str, Any])
async def get_match_video_url(match_id: UUID):
    """
    Generate a signed URL for a specific match video.
    The frontend provides the match ID, and the signed URL is returned.
    """
    try:
        video_path = f"matches/{match_id}.mp4"
        signed_url = storage_client.generate_signed_url(video_path)
        
        if not signed_url:
            raise HTTPException(status_code=404, detail="Could not generate signed URL for video")
            
        return {
            "match_id": str(match_id),
            "video_signed_url": signed_url
        }
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Error generating signed URL: {str(e)}")

@router.get("/{match_id}/events", response_model=Dict[str, Any])
async def get_match_events(match_id: UUID, db: AsyncSession = Depends(get_db)):
    """
    Get all granular events (passes, shots, goals) for a specific match, sorted by time.
    """
    try:
        # Fetch events from the database
        query = text("""
            SELECT event_type, m_player_id, m_team_id, clock_hms, details 
            FROM public.event_timestamps 
            WHERE match_id = :mid 
            ORDER BY clock_hms ASC
        """)
        result = await db.execute(query, {"mid": str(match_id)})
        rows = result.mappings().all()

        events = []
        for row in rows:
            event_dict = dict(row)
            # details is JSONB, SQLAlchemy should handle it, but being safe
            if isinstance(event_dict["details"], str):
                import json
                event_dict["details"] = json.loads(event_dict["details"])
            events.append(event_dict)

        return {
            "match_id": str(match_id),
            "count": len(events),
            "events": events
        }

    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Failed to fetch match events: {str(e)}")
