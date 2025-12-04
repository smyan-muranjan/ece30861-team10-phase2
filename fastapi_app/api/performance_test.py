"""
Performance Test Endpoint
Populates the registry with 500 models for load testing.
"""

import logging
from fastapi import APIRouter, Header, HTTPException
from ..models import ArtifactType
from ..services import ingestion_service

logger = logging.getLogger(__name__)
router = APIRouter()


@router.post("/performance_test", status_code=201)
async def setup_performance_test(
    x_authorization: str = Header(None, alias="X-Authorization"),
):
    """
    Setup the registry for performance testing.
    1. Downloads 'Tiny-LLM' (real ingestion).
    2. Creates 499 dummy artifact entries with small text files.
    """
    # Authentication check (placeholder)
    if not x_authorization:
        logger.warning("Missing X-Authorization header for performance test setup")

    target_url = "https://huggingface.co/arnir0/Tiny-LLM"
    base_name = "Tiny-LLM"
    
    try:
        # 1. Ingest the real base model
        logger.info(f"Setting up performance test with model: {target_url}")
        
        try:
            # Use the full ingestion flow for the first one
            # This ensures we have at least one real, fully rated model
            # Note: This might fail if it already exists, which is fine, we catch 409
            await ingestion_service.ingest_artifact(
                url=target_url,
                artifact_type=ArtifactType.model,
                name_override=base_name
            )
            logger.info("Base model created successfully.")
        except HTTPException as e:
            if e.status_code == 409:
                logger.info("Base model already exists.")
            else:
                raise e
            
        # 2. Create 499 dummy artifacts
        logger.info("Creating 499 dummy artifacts...")
        
        created_count = 0
        
        for i in range(1, 500):
            dummy_name = f"{base_name}-dummy-{i}"
            
            # Use the simplified dummy ingestion
            await ingestion_service.ingest_dummy_artifact(
                url=target_url, # Keep same URL for reference
                name=dummy_name,
                version="v1"
            )
            created_count += 1
            
            if i % 50 == 0:
                logger.info(f"Created {i} dummy artifacts...")
            
        logger.info(f"Performance test setup complete. Created {created_count} new dummy artifacts.")
        return {"message": f"Performance test setup complete. New Dummies: {created_count}"}

    except Exception as e:
        logger.error(f"Performance test setup failed: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail=str(e))
