"""
Security utilities for authentication, authorization, and validation
"""
from fastapi import HTTPException, status, Depends, Security
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials, APIKeyHeader
from typing import Optional
import logging
from app.core.config import settings

logger = logging.getLogger(__name__)

# Security schemes
api_key_header = APIKeyHeader(name="X-API-Key", auto_error=False)
bearer_scheme = HTTPBearer(auto_error=False)


async def verify_api_key(
    api_key: Optional[str] = Security(api_key_header)
) -> str:
    """
    Verify API key from X-API-Key header.
    Always requires API key if one is configured in settings.
    """
    # If no API key is configured in settings, raise error
    if not settings.api_key:
        if settings.is_development():
            logger.error("API key not configured in .env file. Please set API_KEY in your .env file.")
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail="API key not configured. Please set API_KEY in your .env file."
            )
        else:
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail="API key not configured in production"
            )
    
    # Verify the provided API key - always required if API_KEY is set
    if not api_key:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="API key required. Provide X-API-Key header.",
            headers={"WWW-Authenticate": "ApiKey"},
        )
    
    if api_key != settings.api_key:
        logger.warning(f"Invalid API key attempt from client")
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid API key",
            headers={"WWW-Authenticate": "ApiKey"},
        )
    
    return api_key


async def get_current_user(
    api_key: str = Depends(verify_api_key)
) -> dict:
    """
    Get current authenticated user (simplified - can be extended with JWT)
    """
    return {
        "authenticated": True,
        "api_key": api_key if api_key != "dev-mode" else None,
        "mode": "dev" if api_key == "dev-mode" else "production"
    }


# Dependency for protected routes
def require_auth():
    """Dependency to require authentication on routes"""
    return Depends(verify_api_key)

