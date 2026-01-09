from pydantic_settings import BaseSettings, SettingsConfigDict
from pydantic import validator, Field
from typing import List, Optional
import os

class Settings(BaseSettings):
    app_name: str = "abwaab-api"
    env: str = Field(default="dev", description="Environment: dev, staging, production")
    database_url: str = Field(..., description="PostgreSQL connection string")
    
    # Authentication
    api_key: Optional[str] = Field(None, description="API key for authentication (optional in dev)")
    jwt_secret: Optional[str] = Field(None, description="JWT secret key (if using JWT)")
    jwt_algorithm: str = Field(default="HS256", description="JWT algorithm")
    
    # Supabase
    supabase_url: Optional[str] = Field(None, description="Supabase URL")
    supabase_service_role_key: Optional[str] = Field(None, description="Supabase service role key")
    heatmaps_bucket: str = Field(default="match-heatmaps", description="Supabase bucket name")
    
    # Google Cloud Storage
    gcs_bucket_name: str = Field(default="your-bucket-name", description="GCS bucket name for videos")
    google_application_credentials: Optional[str] = Field(None, description="Path to GCS credentials file")
    
    gcs_bucket_name: Optional[str] = None  # <--- ADD THIS LINE
    model_config = SettingsConfigDict(env_file=".env", case_sensitive=False)
    
    # Security
    allowed_origins: List[str] = Field(
        default=["*"], 
        description="Allowed CORS origins (use ['*'] for all, or specific domains)"
    )
    rate_limit_enabled: bool = Field(default=True, description="Enable rate limiting")
    rate_limit_per_minute: int = Field(default=60, description="Requests per minute per IP")
    
    # SSRF Protection
    allowed_domains: List[str] = Field(
        default=[], 
        description="Whitelist of allowed domains for external URL fetching (empty = allow all)"
    )
    max_request_size_mb: int = Field(default=10, description="Maximum request size in MB")
    request_timeout_seconds: int = Field(default=30, description="Request timeout in seconds")
    
    # Database SSL
    db_ssl_mode: str = Field(default="require", description="Database SSL mode: require, verify-full, verify-ca, prefer")
    
    model_config = SettingsConfigDict(env_file=".env", case_sensitive=False, extra="ignore")
    
    @validator('database_url')
    def enforce_db_ssl(cls, v, values):
        """Ensure database URL uses SSL in production"""
        env = values.get('env', 'dev')
        if env == 'production' and 'sslmode' not in v.lower():
            # Add sslmode if not present
            separator = '&' if '?' in v else '?'
            v = f"{v}{separator}sslmode={values.get('db_ssl_mode', 'require')}"
        return v
    
    @validator('supabase_service_role_key')
    def validate_supabase_key(cls, v, values):
        """Validate Supabase key if Supabase URL is provided"""
        if values.get('supabase_url') and not v:
            raise ValueError("supabase_service_role_key is required when supabase_url is set")
        if v and len(v) < 20:
            raise ValueError("supabase_service_role_key appears to be invalid (too short)")
        return v
    
    @validator('env')
    def validate_env(cls, v):
        """Validate environment value"""
        allowed = ['dev', 'staging', 'production']
        if v not in allowed:
            raise ValueError(f"env must be one of {allowed}")
        return v
    
    def is_production(self) -> bool:
        """Check if running in production"""
        return self.env == "production"
    
    def is_development(self) -> bool:
        """Check if running in development"""
        return self.env == "dev"

settings = Settings()
