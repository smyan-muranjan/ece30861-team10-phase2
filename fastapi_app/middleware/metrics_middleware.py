"""
Metrics Middleware
Automatically tracks API requests and publishes to CloudWatch
"""

import time
import logging
from typing import Callable

from fastapi import Request, Response
from starlette.middleware.base import BaseHTTPMiddleware

logger = logging.getLogger(__name__)

# Lazy import to avoid dependency if CloudWatch not enabled
_cloudwatch_service = None


def get_cloudwatch_service():
    """Lazy import of cloudwatch service"""
    global _cloudwatch_service
    if _cloudwatch_service is None:
        try:
            import os
            # Only import if CloudWatch is enabled
            if os.environ.get("USE_CLOUDWATCH", "false").lower() == "true":
                from fastapi_app.services.cloudwatch_service import record_api_request
                _cloudwatch_service = record_api_request
            else:
                _cloudwatch_service = None
        except ImportError:
            _cloudwatch_service = None
    return _cloudwatch_service


class MetricsMiddleware(BaseHTTPMiddleware):
    """
    Middleware to automatically track API requests
    
    Publishes metrics to CloudWatch:
    - APIRequests: Count of requests per route
    - APIErrors: Count of errors (status >= 400)
    - APILatency: Request latency in milliseconds
    """
    
    async def dispatch(self, request: Request, call_next: Callable) -> Response:
        # Skip health checks to avoid metric spam
        if request.url.path == "/health":
            return await call_next(request)
        
        # Record start time
        start_time = time.time()
        
        # Process request
        response = await call_next(request)
        
        # Calculate latency
        latency_ms = (time.time() - start_time) * 1000
        
        # Publish metrics (if CloudWatch enabled)
        record_func = get_cloudwatch_service()
        if record_func:
            try:
                route = request.url.path
                status_code = response.status_code
                record_func(route, status_code, latency_ms)
            except Exception as e:
                # Don't fail request if metrics fail
                logger.debug(f"Failed to record metrics: {e}")
        
        return response

