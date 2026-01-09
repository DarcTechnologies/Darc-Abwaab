"""
Custom middleware for security, rate limiting, and request handling
"""
from fastapi import Request, HTTPException, status
from fastapi.responses import JSONResponse
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.middleware.cors import CORSMiddleware
from slowapi import Limiter, _rate_limit_exceeded_handler
from slowapi.util import get_remote_address
from slowapi.errors import RateLimitExceeded
import time
import logging
from app.core.config import settings

logger = logging.getLogger(__name__)

# Initialize rate limiter
limiter = Limiter(
    key_func=get_remote_address,
    default_limits=[f"{settings.rate_limit_per_minute}/minute"] if settings.rate_limit_enabled else []
)


class RequestSizeLimitMiddleware(BaseHTTPMiddleware):
    """Middleware to limit request body size"""
    
    async def dispatch(self, request: Request, call_next):
        if request.method in ("POST", "PUT", "PATCH"):
            content_length = request.headers.get("content-length")
            if content_length:
                max_size = settings.max_request_size_mb * 1024 * 1024
                if int(content_length) > max_size:
                    return JSONResponse(
                        status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
                        content={
                            "detail": f"Request too large. Maximum size: {settings.max_request_size_mb}MB"
                        }
                    )
        
        return await call_next(request)


class RequestTimeoutMiddleware(BaseHTTPMiddleware):
    """Middleware to enforce request timeout"""
    
    async def dispatch(self, request: Request, call_next):
        start_time = time.time()
        timeout = settings.request_timeout_seconds
        
        try:
            response = await call_next(request)
            elapsed = time.time() - start_time
            
            if elapsed > timeout:
                logger.warning(f"Request exceeded timeout: {elapsed:.2f}s > {timeout}s")
                return JSONResponse(
                    status_code=status.HTTP_504_GATEWAY_TIMEOUT,
                    content={"detail": "Request timeout"}
                )
            
            return response
        except Exception as e:
            elapsed = time.time() - start_time
            if elapsed > timeout:
                logger.error(f"Request timeout error: {e}")
                return JSONResponse(
                    status_code=status.HTTP_504_GATEWAY_TIMEOUT,
                    content={"detail": "Request timeout"}
                )
            raise


class SecurityHeadersMiddleware(BaseHTTPMiddleware):
    """Add security headers to responses"""
    
    async def dispatch(self, request: Request, call_next):
        response = await call_next(request)
        
        # Security headers
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["X-XSS-Protection"] = "1; mode=block"
        response.headers["Strict-Transport-Security"] = "max-age=31536000; includeSubDomains"
        
        # Remove server header (security through obscurity)
        if "server" in response.headers:
            del response.headers["server"]
        
        return response


def setup_cors_middleware(app):
    """Configure CORS middleware"""
    origins = settings.allowed_origins
    
    # Handle wildcard
    if origins == ["*"]:
        allow_origins = ["*"]
    else:
        allow_origins = origins
    
    app.add_middleware(
        CORSMiddleware,
        allow_origins=allow_origins,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PUT", "DELETE", "OPTIONS"],
        allow_headers=["*"],
        max_age=3600,
    )


def setup_security_middleware(app):
    """Setup all security middleware"""
    # CORS
    setup_cors_middleware(app)
    
    # Security headers
    app.add_middleware(SecurityHeadersMiddleware)
    
    # Request size limits
    app.add_middleware(RequestSizeLimitMiddleware)
    
    # Request timeout (optional - can be handled by reverse proxy)
    # app.add_middleware(RequestTimeoutMiddleware)
    
    # Rate limiting exception handler
    app.add_exception_handler(RateLimitExceeded, _rate_limit_exceeded_handler)


# Export limiter for use in routes
__all__ = ["limiter", "setup_security_middleware", "setup_cors_middleware"]

