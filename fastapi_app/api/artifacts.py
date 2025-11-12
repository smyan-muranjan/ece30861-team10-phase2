"""
Artifacts endpoints (BASELINE)
Handles CRUD operations, rating, cost, lineage, license checks, etc.
"""
from fastapi import APIRouter, Header, Query, Path, HTTPException, BackgroundTasks, Response
from typing import Optional, List, Dict
import logging
import sys
import os

# Add parent directory to path for imports
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from models import (
    Artifact, ArtifactData, ArtifactMetadata, ArtifactQuery, ArtifactRegEx,
    ArtifactType, AuthenticationToken, EnumerateOffset,
    ModelRating, ArtifactCost, ArtifactLineageGraph, SimpleLicenseCheckRequest,
    ArtifactAuditEntry
)

# Add service imports at top of file
import sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from services.rating_service import rate_artifact, get_artifact_metadata
from services.download_service import download_artifact_to_s3
from services.artifact_service import (
    create_artifact as create_artifact_db,
    save_rating,
    check_artifact_exists
)
from services.s3_service import generate_presigned_download_url

logger = logging.getLogger(__name__)
router = APIRouter()


# === BASELINE ENDPOINTS ===

@router.post("/artifact/{artifact_type}", status_code=201, response_model=Artifact)
async def create_artifact(
    artifact_type: ArtifactType,
    data: ArtifactData,
    background_tasks: BackgroundTasks,
    x_authorization: str = Header(None, alias="X-Authorization")
):
    """
    Register a new artifact (BASELINE)
    
    Process:
    1. Extract metadata from URL
    2. Check if artifact already exists (409)
    3. For MODEL/CODE: Rate first, reject if < 0.5 (424)
    4. For DATASET: Skip rating
    5. Create DB entry
    6. Schedule background S3 upload/ZIP
    7. Return 201 with artifact info
    
    Returns:
        201: Success with artifact metadata and download URL
        400: Invalid URL or missing fields
        409: Artifact already exists
        424: Rating below threshold (MODEL/CODE only)
    """
    try:
        # Step 1: Extract metadata from URL
        logger.info(f"Creating artifact type={artifact_type.value}, url={data.url}")
        
        category, name, version, ctx = await get_artifact_metadata(data.url)
        
        # Validate artifact type matches detected category
        if artifact_type.value.upper() != category.upper():
            raise HTTPException(
                status_code=400,
                detail=f"Artifact type mismatch: path={artifact_type.value}, detected={category}"
            )
        
        # Step 2: Check if artifact already exists
        existing_id = await check_artifact_exists(name, version, category)
        if existing_id:
            raise HTTPException(
                status_code=409,
                detail=f"Artifact already exists with ID {existing_id}"
            )
        
        # Generate S3 paths
        s3_prefix = f"{category.lower()}/{name}/{version}"
        
        # Step 3: Create temporary DB entry for rating
        artifact_id = await create_artifact_db(
            url=data.url,
            category=category,
            name=name,
            version=version,
            s3_prefix=None  # Will be set after upload
        )
        
        # Step 4: Handle DATASET separately (no rating)
        if category.upper() == "DATASET":
            logger.info(f"DATASET artifact - skipping rating, scheduling upload")
            
            # Generate ZIP key
            zip_key = f"downloads/artifact-{artifact_id}.zip"
            
            # Schedule background upload
            background_tasks.add_task(
                upload_dataset_background,
                artifact_id=artifact_id,
                url=data.url,
                s3_prefix=s3_prefix,
                zip_key=zip_key
            )
            
            # Generate presigned URL (ZIP won't exist yet)
            download_url = await generate_presigned_download_url(zip_key)
            
            return Artifact(
                metadata=ArtifactMetadata(
                    name=name,
                    id=artifact_id,
                    type=category.lower(),
                    version=version
                ),
                data=ArtifactData(
                    url=data.url
                )
            )
        
        # Step 5: For MODEL/CODE - rate BEFORE uploading
        logger.info(f"{category} artifact - rating before upload")
        
        try:
            scores, net_score, passes_threshold = await rate_artifact(
                url=data.url,
                resource_id=artifact_id,
                category=category
            )
        except Exception as e:
            # Rating failed - delete artifact and return error
            from services.artifact_service import delete_artifact
            await delete_artifact(artifact_id)
            raise HTTPException(
                status_code=400,
                detail=f"Failed to rate artifact: {str(e)}"
            )
        
        # Step 6: Check if rating passes threshold
        if not passes_threshold:
            # Delete artifact and return 424
            from services.artifact_service import delete_artifact
            await delete_artifact(artifact_id)
            
            raise HTTPException(
                status_code=424,
                detail=f"Artifact rating below threshold (net_score={net_score:.3f}). "
                      f"All metrics must be >= 0.5"
            )
        
        # Step 7: Save rating to database
        await save_rating(artifact_id, scores, net_score)
        logger.info(f"Rating passed (net_score={net_score:.3f}), scheduling upload")
        
        # Step 8: Schedule background upload
        zip_key = f"downloads/artifact-{artifact_id}.zip"
        
        background_tasks.add_task(
            upload_artifact_background,
            artifact_id=artifact_id,
            url=data.url,
            s3_prefix=s3_prefix,
            zip_key=zip_key
        )
        
        # Step 9: Generate presigned URL and return
        download_url = await generate_presigned_download_url(zip_key)
        
        return Artifact(
            metadata=ArtifactMetadata(
                name=name,
                id=artifact_id,
                type=category.lower(),
                version=version
            ),
            data=ArtifactData(
                url=data.url
            )
        )
        
    except HTTPException:
        # Re-raise HTTP exceptions as-is
        raise
    except Exception as e:
        logger.error(f"Unexpected error creating artifact: {e}", exc_info=True)
        raise HTTPException(
            status_code=500,
            detail=f"Internal server error: {str(e)}"
        )


async def upload_dataset_background(artifact_id: int, url: str, s3_prefix: str, zip_key: str):
    """
    Background task to upload dataset to S3
    (Datasets don't need rating, so upload immediately)
    """
    from ..services.zip_service import create_zip_from_s3
    from ..database import get_db
    
    try:
        logger.info(f"Background upload starting for dataset artifact {artifact_id}")
        
        # Step 1: Download and upload to S3
        metadata = await download_artifact_to_s3(url, s3_prefix)
        logger.info(f"Downloaded {metadata.get('file_count', 0)} files to S3")
        
        # Step 2: Create ZIP from uploaded files
        zip_result = await create_zip_from_s3(s3_prefix, zip_key)
        logger.info(f"Created ZIP with {zip_result['file_count']} files, "
                   f"size={zip_result['zip_size_bytes'] / 1024 / 1024:.2f} MB")
        
        # Step 3: Update database with S3 info
        with get_db() as conn:
            cursor = conn.cursor()
            cursor.execute("""
                UPDATE artifacts 
                SET s3_prefix = ?, zip_key = ?
                WHERE id = ?
            """, (s3_prefix, zip_key, artifact_id))
            conn.commit()
        
        logger.info(f"Background upload completed for artifact {artifact_id}")
        
    except Exception as e:
        logger.error(f"Background upload failed for artifact {artifact_id}: {e}", exc_info=True)
        # Mark artifact as failed in database
        try:
            with get_db() as conn:
                cursor = conn.cursor()
                cursor.execute("""
                    UPDATE artifacts SET s3_prefix = NULL, zip_key = NULL WHERE id = ?
                """, (artifact_id,))
                conn.commit()
        except:
            pass


async def upload_artifact_background(artifact_id: int, url: str, s3_prefix: str, zip_key: str):
    """
    Background task to upload MODEL/CODE artifact to S3 after rating passes
    """
    from ..services.zip_service import create_zip_from_s3
    from ..database import get_db
    
    try:
        logger.info(f"Background upload starting for artifact {artifact_id}")
        
        # Step 1: Download and upload to S3
        metadata = await download_artifact_to_s3(url, s3_prefix)
        logger.info(f"Downloaded {metadata.get('file_count', 0)} files to S3")
        
        # Step 2: Create ZIP from uploaded files
        zip_result = await create_zip_from_s3(s3_prefix, zip_key)
        logger.info(f"Created ZIP with {zip_result['file_count']} files, "
                   f"size={zip_result['zip_size_bytes'] / 1024 / 1024:.2f} MB")
        
        # Step 3: Update database with S3 info
        with get_db() as conn:
            cursor = conn.cursor()
            cursor.execute("""
                UPDATE artifacts 
                SET s3_prefix = ?, zip_key = ?
                WHERE id = ?
            """, (s3_prefix, zip_key, artifact_id))
            conn.commit()
        
        logger.info(f"Background upload completed for artifact {artifact_id}")
        
    except Exception as e:
        logger.error(f"Background upload failed for artifact {artifact_id}: {e}", exc_info=True)
        # Mark artifact as failed in database
        try:
            with get_db() as conn:
                cursor = conn.cursor()
                cursor.execute("""
                    UPDATE artifacts SET s3_prefix = NULL, zip_key = NULL WHERE id = ?
                """, (artifact_id,))
                conn.commit()
        except:
            pass



@router.get("/artifacts/{artifact_type}/{id}", response_model=Artifact)
async def get_artifact(
    artifact_type: ArtifactType,
    id: int = Path(..., alias="id"),
    x_authorization: str = Header(None, alias="X-Authorization")
):
    """
    Retrieve artifact metadata by ID (BASELINE)
    
    Returns artifact metadata with download URL for the ZIP file.
    Migrated from lambdas/artifactRetrieve/app.py
    """
    from database import get_db
    
    logger.info(f"Retrieving artifact: type={artifact_type.value}, id={id}")
    
    # Authentication check (placeholder - not enforced yet)
    if not x_authorization:
        logger.warning(f"Missing X-Authorization header for artifact {id}")
        # Uncomment to enforce:
        # raise HTTPException(
        #     status_code=403,
        #     detail="Authentication failed due to invalid or missing AuthenticationToken"
        # )
    
    try:
        # Query database for artifact
        with get_db() as conn:
            cursor = conn.cursor()
            cursor.execute("""
                SELECT id, name, version, type, url, s3_prefix, zip_key
                FROM artifacts
                WHERE id = ?
            """, (id,))
            row = cursor.fetchone()
        
        if not row:
            logger.warning(f"Artifact not found: id={id}")
            raise HTTPException(
                status_code=404,
                detail="Artifact does not exist"
            )
        
        # Unpack row
        artifact_id, name, version, stored_type, url, s3_prefix, zip_key = row
        
        # Validate artifact type matches the requested type
        if stored_type.lower() != artifact_type.value.lower():
            logger.warning(
                f"Artifact type mismatch: requested={artifact_type.value}, "
                f"stored={stored_type} for id={id}"
            )
            raise HTTPException(
                status_code=404,
                detail="Artifact does not exist"
            )
        
        # Generate download URL if ZIP is available
        download_url = None
        if zip_key:
            try:
                # Use storage adapter to support both S3 and local storage
                from services.storage_adapter import generate_download_url
                download_url = generate_download_url(zip_key)
                logger.info(f"Generated download URL for artifact {id}")
            except Exception as e:
                logger.error(f"Failed to generate download URL for artifact {id}: {e}", exc_info=True)
                # Don't fail the request if URL generation fails
                download_url = None
        else:
            logger.warning(f"No zip_key for artifact {id} - background upload may still be in progress")
        
        # Build response
        logger.info(f"Successfully retrieved artifact: name={name}, id={id}, has_download_url={download_url is not None}")
        
        return Artifact(
            metadata=ArtifactMetadata(
                name=name,
                id=str(artifact_id),
                type=artifact_type.value
            ),
            data=ArtifactData(
                url=url,
                download_url=download_url
            )
        )
        
    except HTTPException:
        # Re-raise HTTP exceptions as-is
        raise
    except Exception as e:
        logger.error(f"Unexpected error retrieving artifact {id}: {e}", exc_info=True)
        raise HTTPException(
            status_code=500,
            detail=f"Internal server error: {str(e)}"
        )


@router.put("/artifacts/{artifact_type}/{id}", status_code=200)
async def update_artifact(
    artifact_type: ArtifactType,
    id: int,
    artifact: Artifact,
    x_authorization: str = Header(None, alias="X-Authorization")
):
    """
    Update artifact content (BASELINE)
    """
    # TODO: Validate authentication
    # TODO: Check artifact exists
    # TODO: Update artifact data
    
    logger.info(f"Updating artifact type={artifact_type}, id={id}")
    
    raise HTTPException(
        status_code=501,
        detail="Endpoint not yet implemented"
    )


@router.delete("/artifacts/{artifact_type}/{id}", status_code=200)
async def delete_artifact(
    artifact_type: ArtifactType,
    id: int,
    x_authorization: str = Header(None, alias="X-Authorization")
):
    """
    Delete artifact (NON-BASELINE)
    """
    # TODO: Validate authentication
    # TODO: Delete from database
    # TODO: Delete from S3
    
    logger.info(f"Deleting artifact type={artifact_type}, id={id}")
    
    raise HTTPException(
        status_code=501,
        detail="Endpoint not yet implemented"
    )


@router.post("/artifacts", response_model=List[ArtifactMetadata])
async def list_artifacts(
    queries: List[ArtifactQuery],
    response: Response,
    offset: Optional[str] = Query(None),
    x_authorization: str = Header(None, alias="X-Authorization")
):
    """
    Enumerate/search artifacts (BASELINE)
    Supports name search, version filtering, and pagination
    """
    # TODO: Validate authentication
    # TODO: Parse queries (support "*" for all, regex, version ranges)
    # TODO: Query database with pagination
    # TODO: Set offset header in response
    
    logger.info(f"Listing artifacts with {len(queries)} queries")
    
    raise HTTPException(
        status_code=501,
        detail="Endpoint not yet implemented"
    )


@router.get("/artifact/model/{id}/rate", response_model=ModelRating)
async def rate_model(
    id: int,
    x_authorization: str = Header(None, alias="X-Authorization")
):
    """
    Get rating for a model artifact (BASELINE)
    Returns computed metrics from Phase 1 + new Phase 2 metrics
    """
    # TODO: Validate authentication
    # TODO: Get artifact from database
    # TODO: Return cached rating or compute new one
    # TODO: Return 500 if any metric computation fails
    
    logger.info(f"Rating model id={id}")
    
    raise HTTPException(
        status_code=501,
        detail="Endpoint not yet implemented"
    )


@router.get("/artifact/{artifact_type}/{id}/cost", response_model=Dict)
async def get_artifact_cost(
    artifact_type: ArtifactType,
    id: int,
    dependency: bool = Query(False),
    x_authorization: str = Header(None, alias="X-Authorization")
):
    """
    Get size cost of artifact (BASELINE)
    Returns download size in MB
    """
    # TODO: Validate authentication
    # TODO: Calculate artifact size from S3
    # TODO: If dependency=True, include lineage dependencies
    
    logger.info(f"Getting cost for artifact type={artifact_type}, id={id}")
    
    raise HTTPException(
        status_code=501,
        detail="Endpoint not yet implemented"
    )


@router.get("/artifact/model/{id}/lineage", response_model=ArtifactLineageGraph)
async def get_lineage(
    id: int,
    x_authorization: str = Header(None, alias="X-Authorization")
):
    """
    Get lineage graph for model (BASELINE)
    Parses config.json for parent models/datasets
    """
    # TODO: Validate authentication
    # TODO: Parse artifact's config.json from S3
    # TODO: Build lineage graph
    
    logger.info(f"Getting lineage for model id={id}")
    
    raise HTTPException(
        status_code=501,
        detail="Endpoint not yet implemented"
    )


@router.post("/artifact/model/{id}/license-check", response_model=bool)
async def check_license(
    id: int,
    request: SimpleLicenseCheckRequest,
    x_authorization: str = Header(None, alias="X-Authorization")
):
    """
    Check license compatibility (BASELINE)
    Assess if GitHub project license is compatible with model license
    """
    # TODO: Validate authentication
    # TODO: Get model license from metadata
    # TODO: Get GitHub license from API
    # TODO: Check compatibility using ModelGo logic
    
    logger.info(f"Checking license for model id={id}, github={request.github_url}")
    
    raise HTTPException(
        status_code=501,
        detail="Endpoint not yet implemented"
    )


@router.post("/artifact/byRegEx", response_model=List[ArtifactMetadata])
async def search_by_regex(
    regex_query: ArtifactRegEx,
    x_authorization: str = Header(None, alias="X-Authorization")
):
    """
    Search artifacts by regex (BASELINE)
    Search over names and README content
    """
    # TODO: Validate authentication
    # TODO: Apply regex to artifact names and READMEs
    
    logger.info(f"Searching by regex: {regex_query.regex}")
    
    raise HTTPException(
        status_code=501,
        detail="Endpoint not yet implemented"
    )


@router.get("/artifact/byName/{name}", response_model=List[ArtifactMetadata])
async def get_by_name(
    name: str,
    x_authorization: str = Header(None, alias="X-Authorization")
):
    """
    Get all artifacts with a specific name (NON-BASELINE)
    Multiple versions/IDs may exist
    """
    # TODO: Validate authentication
    # TODO: Query database for all artifacts with this name
    
    logger.info(f"Getting artifacts by name: {name}")
    
    raise HTTPException(
        status_code=501,
        detail="Endpoint not yet implemented"
    )


@router.get("/artifact/{artifact_type}/{id}/audit", response_model=List[ArtifactAuditEntry])
async def get_audit_trail(
    artifact_type: ArtifactType,
    id: int,
    x_authorization: str = Header(None, alias="X-Authorization")
):
    """
    Get audit trail for artifact (NON-BASELINE, Security Track)
    Returns download history and other actions
    """
    # TODO: Validate authentication
    # TODO: Query audit_log table
    
    logger.info(f"Getting audit trail for artifact type={artifact_type}, id={id}")
    
    raise HTTPException(
        status_code=501,
        detail="Endpoint not yet implemented"
    )


@router.delete("/reset", status_code=200)
async def reset_registry(
    x_authorization: str = Header(None, alias="X-Authorization")
):
    """
    Reset registry to default state (BASELINE)
    Clears all artifacts, keeps default admin user
    """
    # TODO: Validate authentication (must be admin)
    # TODO: Clear database
    # TODO: Clear S3 bucket
    
    from database import reset_db
    
    logger.info("Resetting registry")
    reset_db()
    
    return {"message": "Registry reset to default state"}
