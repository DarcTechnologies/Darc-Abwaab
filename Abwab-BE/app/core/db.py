# app/core/db.py
import os
from dotenv import load_dotenv
import logging

from sqlalchemy.ext.asyncio import create_async_engine, async_sessionmaker, AsyncSession
from app.core.config import settings

logger = logging.getLogger(__name__)

# Load .env and override any previously-set OS vars to avoid stale values
load_dotenv(override=True)

# Use DATABASE_URL from settings (which may include sslmode for libpq)
DATABASE_URL = settings.database_url

# Optional: tune via env for different environments
POOL_SIZE = int(os.getenv("DB_POOL_SIZE", "10"))        # per-process connections
MAX_OVERFLOW = int(os.getenv("DB_MAX_OVERFLOW", "20"))  # extra burst capacity
POOL_RECYCLE = int(os.getenv("DB_POOL_RECYCLE", "1800"))# seconds
POOL_TIMEOUT = int(os.getenv("DB_POOL_TIMEOUT", "30"))  # seconds to wait

# Normalize SSL settings for asyncpg.
# asyncpg does NOT accept libpq's `sslmode` query param; if present it can cause:
#   connect() got an unexpected keyword argument 'sslmode'
from urllib.parse import urlparse, parse_qs, urlencode, urlunparse
import ssl

connect_args: dict = {}
DB_SSL_CA_FILE = os.getenv("DB_SSL_CA_FILE")
u = urlparse(DATABASE_URL)
qs = parse_qs(u.query)
sslmode_vals = qs.pop("sslmode", None)
if sslmode_vals:
    sslmode = (sslmode_vals[0] or "").lower()
    if sslmode in {"disable"}:
        connect_args["ssl"] = False
    elif sslmode in {"verify-full", "verify-ca"}:
        ctx = ssl.create_default_context(cafile=DB_SSL_CA_FILE) if DB_SSL_CA_FILE else ssl.create_default_context()
        connect_args["ssl"] = ctx
    else:
        # libpq's sslmode=require does not verify server cert by default.
        # If a CA file is provided, prefer verification using it.
        if DB_SSL_CA_FILE:
            ctx = ssl.create_default_context(cafile=DB_SSL_CA_FILE)
        else:
            ctx = ssl.create_default_context()
            ctx.check_hostname = False
            ctx.verify_mode = ssl.CERT_NONE
        connect_args["ssl"] = ctx
    new_query = urlencode(qs, doseq=True)
    DATABASE_URL = urlunparse(u._replace(query=new_query))
    u = urlparse(DATABASE_URL)
if settings.is_development():
    logger.info(f"[DB] Connecting to {u.hostname}:{u.port}, database={u.path.strip('/')}, SSL enforced: {'sslmode' in DATABASE_URL.lower()}")

# Create engine with SSL enforcement
engine = create_async_engine(
    DATABASE_URL,
    echo=False,  # Set to True for SQL query logging in dev
    pool_pre_ping=True,  # Verify connections before using
    pool_size=POOL_SIZE,
    max_overflow=MAX_OVERFLOW,
    pool_recycle=POOL_RECYCLE,
    pool_timeout=POOL_TIMEOUT,
    connect_args=connect_args,
)

SessionLocal = async_sessionmaker(bind=engine, class_=AsyncSession, expire_on_commit=False)

async def get_session() -> AsyncSession:
    """Get database session with proper cleanup"""
    async with SessionLocal() as session:
        try:
            yield session
        except Exception:
            await session.rollback()
            raise
        finally:
            await session.close()
