"""
Reset endpoint
"""

import logging
import os
import sys

from fastapi import APIRouter, Header, HTTPException

from .. import db_dynamo
from ..database import reset_db

DB_TYPE = os.environ.get("DB_TYPE", "sqlite").lower()

# Add parent directory to path for imports
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


logger = logging.getLogger(__name__)
router = APIRouter()


@router.delete("/reset", status_code=200)
async def reset_registry(
    x_authorization: str = Header(None, alias="X-Authorization"),
):
    """
    Reset the registry to a system default state.

    This clears the database but preserves artifacts in S3/local storage
    to optimize re-ingestion in the course environment.
    """
    # Authentication check (placeholder - not enforced yet)
    if not x_authorization:
        logger.warning("Missing X-Authorization header for reset")
        # Uncomment to enforce:
        # raise HTTPException(
        #     status_code=403,
        #     detail="Authentication failed due to invalid or missing AuthenticationToken"
        # )

    try:
        if DB_TYPE == "dynamodb":
            await db_dynamo.reset_db()
        else:
            reset_db()
        logger.info("Registry reset complete (DB cleared, storage preserved)")
        return {"message": "Registry reset to default state"}

    except Exception as e:
        logger.error(f"Failed to reset registry: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail=f"Internal server error: {str(e)}")
