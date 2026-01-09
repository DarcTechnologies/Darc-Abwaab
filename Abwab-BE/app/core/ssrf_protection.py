"""
SSRF (Server-Side Request Forgery) protection utilities
"""
from fastapi import HTTPException
from urllib.parse import urlparse
import ipaddress
import socket
import logging
from typing import Optional, Set
from app.core.config import settings

logger = logging.getLogger(__name__)

# Blocked IP ranges (private, localhost, link-local, etc.)
BLOCKED_IP_RANGES: Set[ipaddress.IPv4Network] = {
    ipaddress.ip_network("127.0.0.0/8"),      # localhost
    ipaddress.ip_network("10.0.0.0/8"),       # private
    ipaddress.ip_network("172.16.0.0/12"),    # private
    ipaddress.ip_network("192.168.0.0/16"),   # private
    ipaddress.ip_network("169.254.0.0/16"),   # link-local
    ipaddress.ip_network("0.0.0.0/8"),        # invalid
    ipaddress.ip_network("224.0.0.0/4"),      # multicast
}

# Blocked hostnames
BLOCKED_HOSTNAMES = {
    "localhost",
    "127.0.0.1",
    "0.0.0.0",
    "::1",
}


def validate_url(url: str) -> str:
    """
    Validate URL is safe to fetch (SSRF protection).
    Raises HTTPException if URL is unsafe.
    
    Args:
        url: URL to validate
        
    Returns:
        Validated URL string
        
    Raises:
        HTTPException: If URL is unsafe or invalid
    """
    if not url or not isinstance(url, str):
        raise HTTPException(
            status_code=400,
            detail="Invalid URL: URL must be a non-empty string"
        )
    
    # Parse URL
    try:
        parsed = urlparse(url)
    except Exception as e:
        raise HTTPException(
            status_code=400,
            detail=f"Invalid URL format: {str(e)}"
        )
    
    # Only allow HTTP/HTTPS
    if parsed.scheme not in ("http", "https"):
        raise HTTPException(
            status_code=400,
            detail=f"Only HTTP and HTTPS URLs are allowed, got: {parsed.scheme}"
        )
    
    # Validate hostname
    hostname = parsed.hostname
    if not hostname:
        raise HTTPException(
            status_code=400,
            detail="Invalid URL: missing hostname"
        )
    
    # Check blocked hostnames
    hostname_lower = hostname.lower()
    if hostname_lower in BLOCKED_HOSTNAMES:
        raise HTTPException(
            status_code=400,
            detail=f"Blocked hostname: {hostname}"
        )
    
    # Domain whitelist check (if configured)
    if settings.allowed_domains:
        # Check if hostname matches any allowed domain
        is_allowed = False
        for allowed_domain in settings.allowed_domains:
            # Support exact match or subdomain match
            if hostname_lower == allowed_domain.lower() or \
               hostname_lower.endswith(f".{allowed_domain.lower()}"):
                is_allowed = True
                break
        
        if not is_allowed:
            raise HTTPException(
                status_code=400,
                detail=f"Domain not whitelisted: {hostname}. Allowed domains: {', '.join(settings.allowed_domains)}"
            )
    
    # Resolve hostname to IP and check against blocked ranges
    try:
        # Resolve hostname
        ip_addresses = socket.getaddrinfo(hostname, None, socket.AF_INET)
        for addr_info in ip_addresses:
            ip_str = addr_info[4][0]
            ip_obj = ipaddress.ip_address(ip_str)
            
            # Check if IP is in blocked ranges
            for blocked_net in BLOCKED_IP_RANGES:
                if ip_obj in blocked_net:
                    raise HTTPException(
                        status_code=400,
                        detail=f"Blocked IP range: {ip_str} (resolved from {hostname})"
                    )
    except socket.gaierror:
        raise HTTPException(
            status_code=400,
            detail=f"Could not resolve hostname: {hostname}"
        )
    except HTTPException:
        raise
    except Exception as e:
        logger.warning(f"Error validating URL {url}: {e}")
        # In production, be more strict; in dev, log and allow
        if settings.is_production():
            raise HTTPException(
                status_code=400,
                detail="URL validation failed"
            )
    
    return url

