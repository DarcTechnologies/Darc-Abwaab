# app/routers/heatmaps_debug.py
from fastapi import APIRouter, HTTPException
import os

router = APIRouter(prefix="/heatmaps/_debug", tags=["heatmaps-debug"])

@router.get("/env")
def debug_env():
    url = os.getenv("SUPABASE_URL")
    key = os.getenv("SUPABASE_SERVICE_ROLE_KEY")
    bucket = os.getenv("HEATMAPS_BUCKET")
    if not url or not key:
        raise HTTPException(500, "Supabase env vars missing")
    return {
        "supabase_url_present": bool(url),
        "service_role_key_len": len(key or ""),
        "bucket": bucket,
    }
