"""
Authentication endpoints (NON-BASELINE, Security Track)
"""
from fastapi import APIRouter, HTTPException
import logging
import sys
import os

# Add parent directory to path for imports
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from models import AuthenticationRequest

logger = logging.getLogger(__name__)
router = APIRouter()


@router.put("/authenticate", response_model=str, status_code=200)
async def authenticate(request: AuthenticationRequest):
    """
    Authenticate user and return access token (NON-BASELINE)
    Token should be valid for 1000 interactions or 10 hours
    
    Returns 501 if authentication not implemented
    """
    # TODO: Verify username and password
    # TODO: Generate JWT token
    # TODO: Store token in database with expiry
    # TODO: Return bearer token
    
    logger.info(f"Authentication request for user: {request.user.name}")
    
    # For now, return 501 (not implemented)
    # Will implement when working on Security Track
    raise HTTPException(
        status_code=501,
        detail="This system does not support authentication"
    )
