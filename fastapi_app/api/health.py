"""
Health endpoints
"""
from fastapi import APIRouter, Query
from typing import Optional
import logging
from datetime import datetime, timedelta

import sys
import os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from models import HealthComponentCollection, HealthComponentStatus

logger = logging.getLogger(__name__)
router = APIRouter()


@router.get("/health", status_code=200)
async def health_check():
    """
    Lightweight liveness probe (BASELINE)
    Returns HTTP 200 when the registry API is reachable
    """
    return {"status": "healthy", "timestamp": datetime.utcnow().isoformat()}


@router.get("/health/components", response_model=HealthComponentCollection)
async def health_components(
    windowMinutes: int = Query(60, ge=5, le=1440, description="Observation window in minutes"),
    includeTimeline: bool = Query(False, description="Include activity timelines")
):
    """
    Get component health details (NON-BASELINE)
    Return per-component health diagnostics
    """
    # TODO: Implement actual component health checking
    # For now, return stub data
    
    components = [
        HealthComponentStatus(
            component="database",
            status="healthy",
            active_issues=[],
            log_references=[]
        ),
        HealthComponentStatus(
            component="s3_storage",
            status="healthy",
            active_issues=[],
            log_references=[]
        ),
        HealthComponentStatus(
            component="api_server",
            status="healthy",
            active_issues=[],
            log_references=[]
        )
    ]
    
    timeline = None
    if includeTimeline:
        # TODO: Implement actual timeline data
        timeline = {
            "start": (datetime.utcnow() - timedelta(minutes=windowMinutes)).isoformat(),
            "end": datetime.utcnow().isoformat(),
            "events": []
        }
    
    return HealthComponentCollection(
        components=components,
        window_minutes=windowMinutes,
        timeline=timeline
    )
