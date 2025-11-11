"""
Tracks endpoint
"""
from fastapi import APIRouter
import logging

from models import TracksResponse

logger = logging.getLogger(__name__)
router = APIRouter()


@router.get("/tracks", response_model=TracksResponse, status_code=200)
async def get_tracks():
    """
    Get the list of tracks the student plans to implement (BASELINE)
    """
    return TracksResponse(
        plannedTracks=["Access control track"]
    )
