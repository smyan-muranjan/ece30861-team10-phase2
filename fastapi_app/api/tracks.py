"""
Tracks endpoint
"""
from fastapi import APIRouter
import logging
import sys
import os

# Add parent directory to path for imports
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from models import TracksResponse

logger = logging.getLogger(__name__)
router = APIRouter()


@router.get("/tracks", response_model=TracksResponse, status_code=200)
async def get_tracks():
    """
    Get the list of tracks the student plans to implement
    
    Returns:
        TracksResponse: Object containing plannedTracks array
        
    Responses:
        200: Successfully retrieved tracks list
        500: System error (if implementation fails)
    """
    return TracksResponse(
        plannedTracks=["Performance track"]
    )
