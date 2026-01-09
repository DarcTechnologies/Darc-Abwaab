# main.py
import logging
from fastapi import FastAPI, Depends, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import text
from app.core.storage import storage_client
from dotenv import load_dotenv

# Load environment variables first
load_dotenv(override=True)

# Import after env is loaded
from app.core.db import get_session as get_db
from app.core.config import settings
from app.core.middleware import setup_security_middleware, limiter
from app.core.errors import safe_error_detail

# Configure logging
logging.basicConfig(
    level=logging.INFO if settings.is_development() else logging.WARNING,
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s"
)
logger = logging.getLogger(__name__)

# ✅ create the FastAPI app FIRST
app = FastAPI(
    title=settings.app_name,
    description="Abwaab API - Production Ready with Security",
    version="1.0.0",
    docs_url="/docs" if settings.is_development() else None,  # Disable docs in production
    redoc_url="/redoc" if settings.is_development() else None,
)

# Setup security middleware (CORS, rate limiting, security headers, etc.)
setup_security_middleware(app)

# Store limiter in app state for route decorators
app.state.limiter = limiter

# include your routers
# include your routers
from app.routers import player_model_stats, team_model_stats, get_player_model_stats, get_team_model_stats
from app.routers import player_mapping, team_mapping 
from app.routers import player_stats, team_stats   
from app.routers import ingest_match_goals, ingest_events
from app.routers import get_match_goals
from app.routers import process

# Include routers
app.include_router(player_model_stats.router)
app.include_router(team_model_stats.router)
app.include_router(get_player_model_stats.router)
app.include_router(get_team_model_stats.router)

# Supabase-backed endpoints are optional; disable them in local Postgres-only mode.
if settings.supabase_url and settings.supabase_service_role_key:
    from app.routers import heatmaps_upload, heatmaps_debugs, heatmaps_fetch
    app.include_router(heatmaps_upload.router)
    app.include_router(heatmaps_debugs.router)
    app.include_router(heatmaps_fetch.router)
else:
    logger.warning("Supabase not configured; heatmaps routes are disabled")

app.include_router(player_mapping.router)
app.include_router(team_mapping.router)
app.include_router(ingest_match_goals.router)
app.include_router(ingest_events.router)
app.include_router(get_match_goals.router)
app.include_router(process.router)

from app.routers import matches
app.include_router(matches.router)


@app.get("/")
def root():
    """Root endpoint - public access"""
    return {
        "message": "API running. See /health and /health/db",
        "environment": settings.env,
        "version": "1.0.0"
    }

@app.get("/health")
def health():
    """Health check endpoint - public access"""
    return {"ok": True, "environment": settings.env}

@app.get("/health/db")
async def db_health(db: AsyncSession = Depends(get_db)):
    """Database health check - public access"""
    try:
        r = await db.execute(text("select current_database() as db, current_user as usr"))
        row = r.fetchone()
        return {
            "database": row.db,
            "user": row.usr,
            "status": "healthy"
        }
    except Exception as e:
        # Use safe error handling
        detail = safe_error_detail(e, "checking database health")
        logger.error(f"Database health check failed: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail=detail)
