"""
Error handling utilities for production-safe error messages
"""
import logging
from typing import Optional
from fastapi import HTTPException, status
from app.core.config import settings

logger = logging.getLogger(__name__)


def safe_error_detail(
    error: Exception,
    context: str,
    user_message: Optional[str] = None
) -> str:
    """
    Return safe error message based on environment.
    In production, hide internal details; in dev, show more info.
    
    Args:
        error: The exception that occurred
        context: Context string describing what was happening
        user_message: Optional user-friendly message
        
    Returns:
        Safe error message string
    """
    error_id = id(error)  # Simple error ID for tracking
    
    if settings.is_production():
        # Log full error details
        logger.error(
            f"[Error ID: {error_id}] {context}: {error}",
            exc_info=True
        )
        
        # Return generic message to user
        if user_message:
            return f"{user_message} (Error ID: {error_id})"
        return f"An error occurred while {context}. Please contact support with Error ID: {error_id}"
    else:
        # Development: show more details
        return f"{context}: {str(error)}"


def create_safe_http_exception(
    status_code: int,
    error: Exception,
    context: str,
    user_message: Optional[str] = None
) -> HTTPException:
    """
    Create an HTTPException with safe error message.
    
    Args:
        status_code: HTTP status code
        error: The exception
        context: Context string
        user_message: Optional user-friendly message
        
    Returns:
        HTTPException with safe message
    """
    detail = safe_error_detail(error, context, user_message)
    return HTTPException(status_code=status_code, detail=detail)


def handle_database_error(
    error: Exception,
    context: str,
    operation: str = "database operation"
) -> HTTPException:
    """
    Handle database errors with safe error messages.
    
    Args:
        error: Database exception
        context: Context string
        operation: Description of the operation
        
    Returns:
        HTTPException with appropriate status code
    """
    error_type = type(error).__name__
    
    # Map database errors to appropriate HTTP status codes
    if "OperationalError" in error_type or "Connection" in error_type:
        status_code = status.HTTP_503_SERVICE_UNAVAILABLE
        user_message = "Database connection error. Please try again later."
    elif "IntegrityError" in error_type or "constraint" in str(error).lower():
        status_code = status.HTTP_400_BAD_REQUEST
        user_message = "Data validation error. Please check your input."
    else:
        status_code = status.HTTP_500_INTERNAL_SERVER_ERROR
        user_message = f"Error during {operation}."
    
    return create_safe_http_exception(status_code, error, context, user_message)

