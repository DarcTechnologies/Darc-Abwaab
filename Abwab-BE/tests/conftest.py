"""
Pytest configuration and fixtures for testing
"""
import pytest
from fastapi.testclient import TestClient
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine
from sqlalchemy.orm import sessionmaker
from typing import Generator, AsyncGenerator
import os
from dotenv import load_dotenv

# Load test environment variables
load_dotenv(override=True)

# Import after env is loaded
from app.core.config import settings
from app.core.db import get_session
from main import app


# Test database URL (use a test database or in-memory)
TEST_DATABASE_URL = os.getenv(
    "TEST_DATABASE_URL",
    "postgresql+asyncpg://user:password@localhost:5432/test_db"
)


@pytest.fixture(scope="function")
async def db_session() -> AsyncGenerator[AsyncSession, None]:
    """
    Create a test database session.
    In a real scenario, you'd use a test database or transactions.
    """
    engine = create_async_engine(
        TEST_DATABASE_URL,
        echo=False,
        future=True,
    )
    
    async_session = sessionmaker(
        engine, class_=AsyncSession, expire_on_commit=False
    )
    
    async with async_session() as session:
        yield session
        await session.rollback()
    
    await engine.dispose()


@pytest.fixture(scope="function")
def client() -> Generator[TestClient, None, None]:
    """
    Create a synchronous test client for the FastAPI app.
    Use this for simple tests that don't require async.
    """
    with TestClient(app) as test_client:
        yield test_client


@pytest.fixture(scope="function")
async def async_client() -> AsyncGenerator[AsyncClient, None]:
    """
    Create an async test client for the FastAPI app.
    Use this for async endpoint tests.
    """
    async with AsyncClient(app=app, base_url="http://test") as ac:
        yield ac


@pytest.fixture
def api_key() -> str:
    """
    Get the API key for testing.
    """
    return settings.api_key or "test-api-key"


@pytest.fixture
def auth_headers(api_key: str) -> dict:
    """
    Create authentication headers for testing.
    """
    return {"X-API-Key": api_key}

