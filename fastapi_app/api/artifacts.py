"""
Artifacts endpoints (BASELINE)
Handles CRUD operations, rating, cost, lineage, license checks, etc.
"""

import logging
import os
import sys
from typing import Dict, List, Optional

from fastapi import APIRouter, Header, HTTPException, Path, Query, Response

from ..models import (
    Artifact,
    ArtifactAuditEntry,
    ArtifactData,
    ArtifactLineageGraph,
    ArtifactMetadata,
    ArtifactQuery,
    ArtifactRegEx,
    ArtifactType,
    ModelRating,
    SimpleLicenseCheckRequest,
)
from ..services.artifact_service import check_artifact_exists
from ..services.artifact_service import create_artifact as create_artifact_db
from ..services.artifact_service import save_rating
from ..services.download_service import download_artifact_to_s3
from ..services.rating_service import get_artifact_metadata, rate_artifact

# Add parent directory to path for imports
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

# Add service imports at top of file


sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


logger = logging.getLogger(__name__)
router = APIRouter()


# === BASELINE ENDPOINTS ===

# Note: Specific routes MUST be defined before parameterized routes
# to avoid path parameter conflicts (e.g., /artifact/byRegEx before /artifact/{artifact_type})


@router.post("/artifact/byRegEx", response_model=List[ArtifactMetadata])
async def search_by_regex(
    regex_query: ArtifactRegEx,
    x_authorization: str = Header(None, alias="X-Authorization"),
):
    """
    Search for artifacts using regular expression (BASELINE)

    Search for artifacts using regular expression over artifact names and READMEs.
    This is similar to search by name but supports regex patterns.

    Request body:
        regex: Regular expression pattern to search for

    Example regex patterns:
        - ".*?(audience|bert).*" - matches artifacts containing "audience" or "bert"
        - "^openai-.*" - matches artifacts starting with "openai-"
        - ".*-classifier$" - matches artifacts ending with "-classifier"

    Returns:
        200: List of ArtifactMetadata matching the regex
        400: Invalid regex pattern or malformed request
        403: Authentication failed
        404: No artifacts found matching the regex
    """
    from ..services.artifact_service import (
        search_artifacts_by_regex as search_by_regex_service,
    )

    # Validate authentication (placeholder - not enforced yet)
    if not x_authorization:
        logger.warning("Missing X-Authorization header for regex search")
        # Uncomment to enforce:
        # raise HTTPException(
        #     status_code=403,
        #     detail="Authentication failed due to invalid or missing AuthenticationToken"
        # )

    # Validate regex is provided
    if not regex_query.regex or not regex_query.regex.strip():
        raise HTTPException(status_code=400, detail="Missing or empty regex field")

    try:
        logger.info(f"Searching artifacts by regex: {regex_query.regex}")

        # Search artifacts using regex
        results = await search_by_regex_service(regex_query.regex)

        # If no results found, return 404
        if not results:
            raise HTTPException(
                status_code=404, detail="No artifact found under this regex"
            )

        # Convert to ArtifactMetadata response model
        artifacts = [
            ArtifactMetadata(
                name=r["name"],
                id=r["id"],
                type=ArtifactType(r["type"].lower()),  # Ensure lowercase
                version=r.get("version")
            )
            for r in results
        ]

        logger.info(f"Regex search returned {len(artifacts)} artifacts")
        return artifacts

    except HTTPException:
        # Re-raise HTTP exceptions as-is
        raise
    except ValueError as e:
        # Invalid regex pattern
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:
        logger.error(f"Failed to search artifacts by regex: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail=f"Internal server error: {str(e)}")


@router.post(
    "/artifact/{artifact_type}",
    status_code=201,
    response_model=Artifact,
    response_model_exclude_none=True,
)
async def create_artifact(
    artifact_type: ArtifactType,
    data: ArtifactData,
    x_authorization: str = Header(None, alias="X-Authorization"),
):
    """
    Register a new artifact (BASELINE) - Synchronous version

    Process:
    1. Extract metadata from URL
    2. Check if artifact already exists (409)
    3. For MODEL/CODE: Rate first, reject if < 0.5 (424)
    4. For DATASET: Skip rating
    5. Download artifact to storage
    6. Create ZIP file
    7. Save to database
    8. Return 201 with artifact info and download URL

    Returns:
        201: Success with artifact metadata and download URL
        400: Invalid URL or missing fields
        409: Artifact already exists
        424: Rating below threshold (MODEL/CODE only)
    """
    from fastapi_app.database import get_db
    from fastapi_app.services import storage_adapter
    from fastapi_app.services.zip_service import create_zip_from_storage

    try:
        # Step 1: Extract metadata from URL
        logger.info(f"Creating artifact type={artifact_type.value}, url={data.url}")

        category, extracted_name, version, ctx = await get_artifact_metadata(
            data.url, expected_category=artifact_type.value
        )

        # Default name to extracted name
        name = extracted_name

        # Override name if provided in request body
        if data.name:
            logger.info(f"Overriding artifact name with provided name: {data.name}")
            name = data.name

        # Validate artifact type matches detected category
        if artifact_type.value.upper() != category.upper():
            raise HTTPException(
                status_code=400,
                detail=f"Artifact type mismatch: path={artifact_type.value}, detected={category}",
            )

        # Step 2: Check if artifact already exists
        # Check using the name we will save to DB (the overridden one if provided)
        # OR should we check using the extracted name?
        # If we check using extracted name, we might block creating a new
        # artifact with same content but different name.
        # But if we check using overridden name, we allow duplicates in DB
        # pointing to same S3 content.
        # The user wants to reuse S3 content. So duplicates in DB are probably
        # expected if they are renaming.
        # However, `check_artifact_exists` checks by (name, version, category).
        existing_id = await check_artifact_exists(name, version, category)
        if existing_id:
            raise HTTPException(
                status_code=409, detail=f"Artifact already exists with ID {existing_id}"
            )

        # Generate storage paths using EXTRACTED name to preserve S3 structure
        s3_prefix = f"{category.lower()}/{extracted_name}/{version}"

        # Step 3: Create temporary DB entry for rating
        artifact_id = await create_artifact_db(
            url=data.url,
            category=category,
            name=name,
            version=version,
            s3_prefix=None,  # Will be set after upload
        )

        # New design: Mirror S3 structure in downloads/ and use generic name
        # e.g. downloads/model/bert-base-uncased/v1/archive.tar
        zip_key = f"downloads/{s3_prefix}/archive.tar"

        # Step 4: Only rate MODELS before uploading (skip rating for DATASET and CODE)
        if category.upper() == "MODEL":
            logger.info("MODEL artifact - rating before upload")

            try:
                # Pass the context to avoid rebuilding it
                scores, net_score, passes_threshold, latencies = await rate_artifact(
                    url=data.url,
                    resource_id=artifact_id,
                    category=category,
                    ctx=ctx,  # Reuse context from metadata extraction
                )
            except Exception as e:
                # Rating failed - delete artifact and return error
                from ..services.artifact_service import delete_artifact

                await delete_artifact(artifact_id)
                raise HTTPException(
                    status_code=400, detail=f"Failed to rate artifact: {str(e)}"
                )

            # Check if rating passes threshold
            if not passes_threshold:
                # Delete artifact and return 424
                from ..services.artifact_service import delete_artifact

                await delete_artifact(artifact_id)

                raise HTTPException(
                    status_code=424,
                    detail=f"Artifact rating below threshold (net_score={net_score:.3f}). "
                    f"All metrics must be >= 0.5",
                )

            # Merge scores and latencies for saving
            combined_scores = {**scores, **latencies}

            # Save rating to database
            await save_rating(artifact_id, combined_scores, net_score, name, category)
            logger.info(
                f"Rating passed (net_score={net_score:.3f}), proceeding with upload"
            )
        else:
            logger.info("Non-model artifact - skipping rating")

        # Step 5: Download artifact to storage (S3 or local)
        logger.info(f"Downloading artifact to storage: {s3_prefix}")

        # Optimization: Check if artifacts already exist
        existing_files = await storage_adapter.list_objects(s3_prefix)
        if existing_files:
            logger.info(f"Artifacts already exist at {s3_prefix}. Skipping download.")
            # Mock metadata for logging
            metadata = {"file_count": len(existing_files)}
        else:
            metadata = await download_artifact_to_s3(data.url, s3_prefix)
            logger.info(f"Downloaded {metadata.get('file_count', 0)} files to storage")

        # Step 6: Create ZIP (TAR) file
        logger.info(f"Creating archive file: {zip_key}")

        # Check if archive already exists
        if storage_adapter.object_exists(zip_key):
            logger.info(f"Archive already exists at {zip_key}. Skipping creation.")
            zip_result = {
                "file_count": metadata.get("file_count", 0),
                "zip_size_bytes": 0,  # Unknown without head_object, but acceptable for now
                "cached": True,
            }
        else:
            # Optimization: For Kaggle datasets, check if a pre-made ZIP exists
            # This avoids zipping huge datasets on the fly
            kaggle_premade_zip = f"downloads/{name}.zip"
            if "kaggle.com" in data.url and storage_adapter.object_exists(
                kaggle_premade_zip
            ):
                logger.info(
                    f"Found pre-made Kaggle ZIP at {kaggle_premade_zip}. "
                    "Using it instead of creating new archive."
                )
                zip_key = kaggle_premade_zip
                # Dummy result for logging
                zip_result = {"file_count": 1, "zip_size_bytes": 0}
            else:
                zip_result = await create_zip_from_storage(s3_prefix, zip_key)
                logger.info(
                    f"Created archive with {zip_result['file_count']} files, "
                    f"size={zip_result['zip_size_bytes'] / 1024 / 1024:.2f} MB"
                )

        # Step 7: Update database with storage info
        with get_db() as conn:
            cursor = conn.cursor()
            cursor.execute(
                """
                UPDATE artifacts
                SET s3_prefix = ?, zip_key = ?
                WHERE id = ?
            """,
                (s3_prefix, zip_key, artifact_id),
            )
            conn.commit()

        # Step 7.5: Build lineage graph (for models)
        if category.upper() == "MODEL":
            try:
                from ..services.lineage_service import build_lineage_graph

                logger.info(f"Building lineage graph for artifact {artifact_id}")
                await build_lineage_graph(artifact_id, readme_content=ctx.readme_text)
            except Exception as e:
                logger.warning(f"Failed to build lineage graph: {e}")
                # Don't fail the request, just log it

        # Step 8: Generate download URL and return
        download_url = storage_adapter.generate_download_url(zip_key)
        logger.info(f"Artifact {artifact_id} created successfully with download URL")

        return Artifact(
            metadata=ArtifactMetadata(
                name=name, id=artifact_id, type=ArtifactType(category.lower())
            ),
            data=ArtifactData(
                url=data.url, download_url=download_url, JSProgram=None, name=name
            ),
        )

    except HTTPException:
        # Re-raise HTTP exceptions as-is
        raise
    except Exception as e:
        logger.error(f"Unexpected error creating artifact: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail=f"Internal server error: {str(e)}")


@router.get(
    "/artifacts/{artifact_type}/{id}",
    response_model=Artifact,
    response_model_exclude_none=True,
)
async def get_artifact(
    artifact_type: ArtifactType,
    id: str = Path(..., alias="id"),
    x_authorization: str = Header(None, alias="X-Authorization"),
):
    """
    Retrieve artifact metadata by ID (BASELINE)

    Returns artifact metadata with download URL for the ZIP file.
    Migrated from lambdas/artifactRetrieve/app.py
    """
    from ..database import get_db

    logger.info(f"Retrieving artifact: type={artifact_type.value}, id={id}")

    # Validate ID is an integer
    try:
        id_int = int(id)
    except ValueError:
        raise HTTPException(status_code=404, detail="Artifact ID must be an integer")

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
            cursor.execute(
                """
                SELECT id, name, version, type, url, s3_prefix, zip_key
                FROM artifacts
                WHERE id = ?
            """,
                (id_int,),
            )
            row = cursor.fetchone()

        if not row:
            logger.warning(f"Artifact not found: id={id}")
            raise HTTPException(status_code=404, detail="Artifact does not exist")

        # Unpack row - ensure all required fields are present
        artifact_id, name, version, stored_type, url, s3_prefix, zip_key = row

        # Validate required fields are not None
        if not name:
            logger.error(f"Artifact {id} has no name in database")
            raise HTTPException(
                status_code=500, detail="Artifact data is corrupted (missing name)"
            )
        if not url:
            logger.error(f"Artifact {id} has no URL in database")
            raise HTTPException(
                status_code=500, detail="Artifact data is corrupted (missing URL)"
            )
        if not stored_type:
            logger.error(f"Artifact {id} has no type in database")
            raise HTTPException(
                status_code=500, detail="Artifact data is corrupted (missing type)"
            )

        # Validate artifact type matches the requested type
        if stored_type.lower() != artifact_type.value.lower():
            logger.warning(
                f"Artifact type mismatch: requested={artifact_type.value}, "
                f"stored={stored_type} for id={id}"
            )
            raise HTTPException(status_code=404, detail="Artifact does not exist")

        # Generate download URL if ZIP is available
        download_url = None
        if zip_key:
            try:
                # Use storage adapter to support both S3 and local storage
                from ..services.storage_adapter import generate_download_url

                download_url = generate_download_url(zip_key)
                logger.info(f"Generated download URL for artifact {id}")
            except Exception as e:
                logger.error(
                    f"Failed to generate download URL for artifact {id}: {e}",
                    exc_info=True,
                )
                # Don't fail the request if URL generation fails
                download_url = None
        else:
            logger.warning(
                f"No zip_key for artifact {id} - background upload may still be in progress"
            )

        # Build response - ensure all required fields are valid
        logger.info(
            f"Successfully retrieved artifact: name={name}, id={id}, "
            f"has_download_url={download_url is not None}"
        )

        try:
            artifact_response = Artifact(
                metadata=ArtifactMetadata(
                    name=str(name), id=int(artifact_id), type=ArtifactType(artifact_type.value)
                ),
                data=ArtifactData(
                    url=str(url), download_url=download_url, JSProgram=None, name=str(name)
                ),
            )
            return artifact_response
        except Exception as e:
            logger.error(
                f"Failed to construct Artifact response object: {e}",
                exc_info=True,
            )
            raise HTTPException(
                status_code=500,
                detail=f"Failed to construct response: {str(e)}"
            )

    except HTTPException:
        # Re-raise HTTP exceptions as-is
        raise
    except Exception as e:
        logger.error(f"Unexpected error retrieving artifact {id}: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail=f"Internal server error: {str(e)}")


@router.put("/artifacts/{artifact_type}/{id}", status_code=200)
async def update_artifact(
    artifact_type: ArtifactType,
    id: int,
    artifact: Artifact,
    x_authorization: str = Header(None, alias="X-Authorization"),
):
    """
    Update artifact content (BASELINE)

    The name and id must match the existing artifact.
    The artifact source (from artifact_data.url) will replace the previous contents.
    Does not re-rate the artifact, only updates the stored files.
    """
    from ..database import get_db
    from ..services import storage_adapter
    from ..services.artifact_service import update_artifact as update_artifact_db
    from ..services.download_service import download_artifact_to_storage
    from ..services.storage_adapter import delete_objects
    from ..services.zip_service import create_zip_from_storage

    logger.info(f"Updating artifact type={artifact_type}, id={id}")

    # Authentication check (placeholder - not enforced yet)
    if not x_authorization:
        logger.warning(f"Missing X-Authorization header for update artifact {id}")
        # Uncomment to enforce:
        # raise HTTPException(
        #     status_code=403,
        #     detail="Authentication failed due to invalid or missing AuthenticationToken"
        # )

    try:
        # Step 1: Validate metadata - name and id must match
        if str(artifact.metadata.id) != str(id):
            logger.warning(
                f"ID mismatch: path id={id}, metadata id={artifact.metadata.id}"
            )
            raise HTTPException(
                status_code=400,
                detail="The artifact id in the request body must match the id in the path",
            )

        # Step 2: Check if artifact exists and verify type
        with get_db() as conn:
            cursor = conn.cursor()
            cursor.execute(
                """
                SELECT id, name, type, s3_prefix, zip_key
                FROM artifacts
                WHERE id = ?
            """,
                (id,),
            )
            row = cursor.fetchone()

        if not row:
            logger.warning(f"Artifact not found: id={id}")
            raise HTTPException(status_code=404, detail="Artifact does not exist")

        artifact_id, db_name, db_type, old_s3_prefix, old_zip_key = row

        # Verify artifact type matches
        if db_type.lower() != artifact_type.value.lower():
            logger.warning(
                f"Type mismatch: requested={artifact_type.value}, stored={db_type}"
            )
            raise HTTPException(
                status_code=400,
                detail=f"Artifact type mismatch. Expected {db_type}, got {artifact_type.value}",
            )

        # Verify name matches
        if db_name != artifact.metadata.name:
            logger.warning(
                f"Name mismatch: metadata name={artifact.metadata.name}, db name={db_name}"
            )
            raise HTTPException(
                status_code=400,
                detail=(
                    "The artifact name in the request body must match "
                    "the existing artifact name"
                ),
            )

        # Step 3: Delete old files from storage
        if old_s3_prefix:
            logger.info(f"Deleting old files at prefix: {old_s3_prefix}")
            deleted_count = delete_objects(old_s3_prefix)
            logger.info(f"Deleted {deleted_count} old files")

        if old_zip_key:
            logger.info(f"Deleting old zip: {old_zip_key}")
            from ..services.storage_adapter import delete_from_storage

            try:
                delete_from_storage(old_zip_key)
            except Exception as e:
                logger.warning(f"Failed to delete old zip (may not exist): {e}")

        # Step 4: Download new artifact content to storage
        # Parse name and version from the new URL
        from ..services.rating_service import get_artifact_metadata as extract_metadata

        new_category, new_name, new_version, _ = await extract_metadata(
            artifact.data.url
        )

        # Verify the category matches the artifact type
        if new_category.upper() != artifact_type.value.upper():
            raise HTTPException(
                status_code=400,
                detail=f"URL category mismatch: expected {artifact_type.value}, got {new_category}",
            )

        # Generate new storage prefix
        import time

        timestamp = int(time.time())
        s3_prefix = f"{artifact_type.value}/{new_name}/{new_version}-{timestamp}/"

        logger.info(f"Downloading updated artifact to: {s3_prefix}")
        download_result = await download_artifact_to_storage(
            artifact.data.url, s3_prefix
        )
        logger.info(f"Downloaded {download_result.get('file_count', 0)} files")

        # Step 5: Create new ZIP (TAR) file
        # Ensure no double slashes if s3_prefix has trailing slash
        clean_prefix = s3_prefix.rstrip("/")
        zip_key = f"downloads/{clean_prefix}/archive.tar"

        logger.info(f"Creating new archive file: {zip_key}")

        # Check if archive already exists
        if storage_adapter.object_exists(zip_key):
            logger.info(f"Archive already exists at {zip_key}. Skipping creation.")
            zip_result = {
                "file_count": download_result.get("file_count", 0),
                "zip_size_bytes": 0,
                "cached": True,
            }
        else:
            zip_result = await create_zip_from_storage(s3_prefix, zip_key)
            logger.info(f"Created archive with {zip_result['file_count']} files")

        # Step 6: Update database
        updated = await update_artifact_db(
            artifact_id=artifact_id,
            url=artifact.data.url,
            s3_prefix=s3_prefix,
            zip_key=zip_key,
        )

        if not updated:
            raise HTTPException(
                status_code=404, detail="Failed to update artifact in database"
            )

        logger.info(f"Successfully updated artifact {artifact_id}")
        return {"message": "Artifact is updated"}

    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Unexpected error updating artifact: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail=f"Internal server error: {str(e)}")


@router.delete("/artifacts/{artifact_type}/{id}", status_code=200)
async def delete_artifact(
    artifact_type: ArtifactType,
    id: str,
    x_authorization: str = Header(None, alias="X-Authorization"),
):
    """
    Delete artifact (NON-BASELINE)
    """
    from ..database import get_db
    from ..services.artifact_service import delete_artifact as delete_artifact_db

    logger.info(f"Deleting artifact type={artifact_type}, id={id}")

    # Authentication check (placeholder - not enforced yet)
    if not x_authorization:
        logger.warning(f"Missing X-Authorization header for delete artifact {id}")
        # Uncomment to enforce:
        # raise HTTPException(
        #     status_code=403,
        #     detail="Authentication failed due to invalid or missing AuthenticationToken"
        # )

    # Validate ID is an integer
    try:
        id_int = int(id)
    except ValueError:
        raise HTTPException(status_code=404, detail="Artifact ID must be an integer")

    try:
        # Step 1: Check if artifact exists and get storage info
        with get_db() as conn:
            cursor = conn.cursor()
            cursor.execute(
                """
                SELECT id, name, type, s3_prefix, zip_key
                FROM artifacts
                WHERE id = ?
            """,
                (id_int,),
            )
            row = cursor.fetchone()

        if not row:
            logger.warning(f"Artifact not found for deletion: id={id}")
            raise HTTPException(status_code=404, detail="Artifact does not exist")

        artifact_id, name, stored_type, s3_prefix, zip_key = row

        # Step 2: Verify artifact type matches
        if stored_type.lower() != artifact_type.value.lower():
            logger.warning(
                f"Type mismatch for deletion: requested={artifact_type.value}, "
                f"stored={stored_type} for id={id}"
            )
            raise HTTPException(status_code=404, detail="Artifact does not exist")

        # Step 3: Delete files from storage - SKIPPED
        # We preserve S3/local storage to allow caching/reuse if the artifact is re-created
        logger.info(
            f"Preserving storage files for potential reuse: {s3_prefix}, {zip_key}"
        )

        # Step 4: Delete from database
        deleted = await delete_artifact_db(id_int)

        if not deleted:
            # This shouldn't happen since we checked existence, but just in case
            raise HTTPException(status_code=404, detail="Artifact does not exist")

        logger.info(f"Successfully deleted artifact {id}")
        return {"message": "Artifact is deleted"}

    except HTTPException:
        # Re-raise HTTP exceptions as-is
        raise
    except Exception as e:
        logger.error(f"Unexpected error deleting artifact {id}: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail=f"Internal server error: {str(e)}")


@router.post("/artifacts", response_model=List[ArtifactMetadata])
async def list_artifacts(
    queries: List[ArtifactQuery],
    response: Response,
    offset: Optional[str] = Query(None),
    x_authorization: str = Header(None, alias="X-Authorization"),
):
    """
    Enumerate/search artifacts (BASELINE)

    Supports:
    - Name search (including "*" for all artifacts)
    - Type filtering (model, dataset, code)
    - Pagination via offset parameter

    Query behavior:
    - Multiple queries are combined with OR logic
    - Each query can specify a name and optional type filters
    - Name "*" returns all artifacts

    Returns:
        List of ArtifactMetadata matching the queries
        Response header includes 'offset' for pagination

    Status codes:
        200: Success with artifact list
        400: Malformed query
        403: Authentication failed
        413: Too many results
    """
    from ..services.artifact_service import search_artifacts

    if not queries:
        raise HTTPException(
            status_code=400, detail="At least one query must be provided"
        )

    logger.info(f"Received artifact search query: {queries}")

    # Parse offset (defaults to 0)
    current_offset = int(offset) if offset else 0
    page_size = 100  # Results per page
    max_results = 1000  # Maximum total results to prevent overload

    try:
        # Collect results from all queries
        all_results = []
        seen_ids = set()

        for query in queries:
            # Extract query parameters
            name = query.name
            types = [t.value for t in query.types] if query.types else None

            # Search artifacts
            results, total_count = await search_artifacts(
                name=name, types=types, limit=page_size, offset=current_offset
            )

            # Deduplicate results across queries
            for result in results:
                if result["id"] not in seen_ids:
                    seen_ids.add(result["id"])
                    all_results.append(result)

        # Check if too many results
        if len(all_results) > max_results:
            raise HTTPException(
                status_code=413,
                detail=(
                    f"Query returned too many results "
                    f"({len(all_results)} > {max_results}). "
                    "Please refine your search."
                ),
            )

        # Calculate next offset
        next_offset = current_offset + len(all_results)

        # Set pagination header
        response.headers["offset"] = str(next_offset)

        # Convert to ArtifactMetadata response model
        artifacts = [
            ArtifactMetadata(
                name=r["name"],
                id=r["id"],
                type=ArtifactType(r["type"].lower()),  # Ensure lowercase
                version=r.get("version")
            )
            for r in all_results
        ]

        logger.info(f"Returning {len(artifacts)} artifacts, next_offset={next_offset}")
        return artifacts

    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Failed to list artifacts: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail=f"Internal server error: {str(e)}")


@router.get("/artifact/model/{id}/rate", response_model=ModelRating)
async def rate_model(
    id: str, x_authorization: str = Header(None, alias="X-Authorization")
):
    """
    Get rating for a model artifact (BASELINE)

    Returns computed metrics from Phase 1 + Phase 2:
    - BusFactor, Correctness, RampUp, ResponsiveMaintainer
    - LicenseScore, GoodPinningPractice, PullRequest
    - NetScore (overall score)
    - Reproducibility (0=no code, 0.5=runs with debugging, 1=runs perfectly)
    - Reviewedness (fraction of code reviewed, -1 if no GitHub)
    - TreeScore (average score of parent models)

    Returns:
        200: ModelRating with all computed metrics
        400: Invalid artifact_id
        403: Authentication failed
        404: Artifact does not exist
        500: Rating computation failed
    """
    from ..services.artifact_service import get_artifact_by_id, get_rating

    # Validate ID is an integer
    try:
        id_int = int(id)
    except ValueError:
        raise HTTPException(status_code=404, detail="Artifact ID must be an integer")

    try:
        # Check if artifact exists
        artifact = await get_artifact_by_id(id_int)
        if not artifact:
            raise HTTPException(
                status_code=404, detail=f"Artifact with id {id} does not exist"
            )

        # Verify it's a model type
        if artifact["type"] != "model":
            raise HTTPException(
                status_code=400,
                detail=f"Artifact {id} is not a model (type: {artifact['type']})",
            )

        # Get cached rating from database
        rating = await get_rating(id_int)

        if not rating:
            raise HTTPException(
                status_code=500,
                detail=(
                    f"Rating not available for artifact {id}. "
                    "The artifact may not have been rated yet."
                ),
            )

        # Convert to ModelRating response model
        return ModelRating(
            name=rating["name"],
            category=rating["category"],
            net_score=rating["net_score"],
            net_score_latency=rating["net_score_latency"],
            ramp_up_time=rating["ramp_up_time"],
            ramp_up_time_latency=rating["ramp_up_time_latency"],
            bus_factor=rating["bus_factor"],
            bus_factor_latency=rating["bus_factor_latency"],
            performance_claims=rating["performance_claims"],
            performance_claims_latency=rating["performance_claims_latency"],
            license=rating["license"],
            license_latency=rating["license_latency"],
            dataset_and_code_score=rating["dataset_and_code_score"],
            dataset_and_code_score_latency=rating["dataset_and_code_score_latency"],
            dataset_quality=rating["dataset_quality"],
            dataset_quality_latency=rating["dataset_quality_latency"],
            code_quality=rating["code_quality"],
            code_quality_latency=rating["code_quality_latency"],
            reproducibility=rating["reproducibility"],
            reproducibility_latency=rating["reproducibility_latency"],
            reviewedness=rating["reviewedness"],
            reviewedness_latency=rating["reviewedness_latency"],
            tree_score=rating["tree_score"],
            tree_score_latency=rating["tree_score_latency"],
            size_score=rating["size_score"],
            size_score_latency=rating["size_score_latency"],
        )

    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Failed to get rating for artifact {id}: {e}", exc_info=True)
        raise HTTPException(
            status_code=500,
            detail=f"The artifact rating system encountered an error: {str(e)}",
        )


@router.get("/artifact/{artifact_type}/{id}/cost", response_model=Dict)
async def get_artifact_cost(
    artifact_type: ArtifactType,
    id: str,
    dependency: bool = Query(False),
    x_authorization: str = Header(None, alias="X-Authorization"),
):
    """
    Get size cost of artifact (BASELINE)
    Returns download size in MB
    """
    from ..services.artifact_service import calculate_artifact_cost, get_artifact_by_id

    # Validate authentication (placeholder - not enforced yet)
    if not x_authorization:
        logger.warning(f"Missing X-Authorization header for cost on artifact {id}")
        # Uncomment to enforce:
        # raise HTTPException(
        #     status_code=403,
        #     detail="Authentication failed due to invalid or missing AuthenticationToken"
        # )

    try:
        # Validate ID is an integer
        try:
            id_int = int(id)
        except ValueError:
            raise HTTPException(
                status_code=404, detail="Artifact ID must be an integer"
            )

        logger.info(
            f"Getting cost for artifact type={artifact_type}, id={id}, dependency={dependency}"
        )

        # Verify artifact exists and matches type
        artifact = await get_artifact_by_id(id_int)
        if not artifact:
            raise HTTPException(
                status_code=404, detail=f"Artifact with id {id} does not exist"
            )

        if artifact["type"].lower() != artifact_type.value.lower():
            raise HTTPException(
                status_code=404,  # Spec says 404 for not found
                detail=f"Artifact {id} exists but is not a {artifact_type.value}",
            )

        # Calculate cost
        cost_info = await calculate_artifact_cost(
            id_int, include_dependencies=dependency
        )

        return cost_info

    except HTTPException:
        raise
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))
    except Exception as e:
        logger.error(f"Failed to calculate cost for artifact {id}: {e}", exc_info=True)
        raise HTTPException(
            status_code=500,
            detail=f"The artifact cost calculator encountered an error: {str(e)}",
        )


@router.get("/artifact/model/{id}/lineage", response_model=ArtifactLineageGraph)
async def get_lineage(
    id: str, x_authorization: str = Header(None, alias="X-Authorization")
):
    """
    Get lineage graph for model (BASELINE)
    Parses README.md for parent models/datasets

    Returns a graph structure with nodes (artifacts) and edges (relationships).
    The graph is built by parsing the artifact's README.md file to find parent
    models and training datasets.

    Args:
        id: Model artifact ID
        x_authorization: Authentication token

    Returns:
        ArtifactLineageGraph with nodes and edges

    Status codes:
        200: Lineage graph returned successfully
        404: Artifact not found or not a model
        500: Error building lineage graph
    """
    from ..services.artifact_service import get_artifact_by_id
    from ..services.lineage_service import get_lineage_from_db

    # Validate authentication (placeholder - not enforced yet)
    if not x_authorization:
        logger.warning(f"Missing X-Authorization header for lineage on artifact {id}")
        # Uncomment to enforce:
        # raise HTTPException(
        #     status_code=403,
        #     detail="Authentication failed due to invalid or missing AuthenticationToken"
        # )

    try:
        # Validate ID is an integer
        try:
            id_int = int(id)
        except ValueError:
            raise HTTPException(
                status_code=404, detail="Artifact ID must be an integer"
            )

        logger.info(f"Getting lineage for model id={id}")

        # Verify artifact exists and is a model
        artifact = await get_artifact_by_id(id_int)
        if not artifact:
            raise HTTPException(
                status_code=404, detail=f"Artifact with id {id} does not exist"
            )

        if artifact["type"] != "model":
            raise HTTPException(
                status_code=400,
                detail=f"Lineage only supported for models, got {artifact['type']}",
            )

        # Get lineage graph from DB
        lineage_graph = await get_lineage_from_db(id_int)

        logger.info(
            f"Lineage graph for artifact {id}: {len(lineage_graph.nodes)} nodes, "
            f"{len(lineage_graph.edges)} edges"
        )

        return lineage_graph

    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Failed to get lineage for artifact {id}: {e}", exc_info=True)
        raise HTTPException(
            status_code=500, detail=f"Error building lineage graph: {str(e)}"
        )


@router.post("/artifact/model/{id}/license-check", response_model=bool)
async def check_license(
    id: str,
    request: SimpleLicenseCheckRequest,
    x_authorization: str = Header(None, alias="X-Authorization"),
):
    """
    Check license compatibility (BASELINE)

    Assess whether the GitHub project's license is compatible with the model's license
    for fine-tuning and inference/generation usage.

    Based on ModelGo concepts for license compatibility analysis.

    Args:
        id: Model artifact ID
        request: SimpleLicenseCheckRequest with github_url
        x_authorization: Authentication token

    Returns:
        bool: True if licenses are compatible, False otherwise

    Status codes:
        200: License compatibility analysis produced successfully
        400: Malformed request or unsupported usage context
        403: Authentication failed
        404: Artifact or GitHub project not found
        502: External license information could not be retrieved
    """
    from ..services.artifact_service import get_artifact_by_id
    from ..services.license_service import (
        check_compatibility,
        detect_license_from_github,
        get_model_license_from_db,
    )

    logger.info(
        f"License check requested: model_id={id}, github_url={request.github_url}"
    )

    # Validate ID is an integer
    try:
        id_int = int(id)
    except ValueError:
        raise HTTPException(status_code=404, detail="Artifact ID must be an integer")

    # Validate authentication (placeholder - not enforced yet)
    if not x_authorization:
        logger.warning(
            f"Missing X-Authorization header for license check on artifact {id}"
        )
        # Uncomment to enforce:
        # raise HTTPException(
        #     status_code=403,
        #     detail="Authentication failed due to invalid or missing AuthenticationToken"
        # )

    try:
        # Step 1: Verify artifact exists and is a model
        artifact = await get_artifact_by_id(id_int)
        if not artifact:
            raise HTTPException(
                status_code=404, detail=f"Artifact with id {id} does not exist"
            )

        if artifact["type"] != "model":
            raise HTTPException(
                status_code=400,
                detail=(
                    f"Artifact {id} is not a model (type: {artifact['type']}). "
                    "License check only supported for models."
                ),
            )

        # Step 2: Validate GitHub URL format
        import re

        github_pattern = r"https?://github\.com/([-.\w]+)/([-.\w]+)"
        if not re.match(github_pattern, request.github_url, re.IGNORECASE):
            raise HTTPException(
                status_code=400,
                detail="Invalid GitHub URL format. Expected: https://github.com/owner/repo",
            )

        # Step 3: Get model license
        logger.info(f"Retrieving license for model {id}")
        model_license = get_model_license_from_db(id_int)

        if not model_license or model_license == "unknown":
            logger.warning(f"Model {id} has no detectable license")
            # Return False for conservative approach - can't verify compatibility
            return False

        logger.info(f"Model {id} license: {model_license}")

        # Step 4: Get GitHub project license
        logger.info(f"Retrieving license for GitHub project: {request.github_url}")
        github_license = detect_license_from_github(request.github_url)

        if not github_license or github_license == "unknown":
            logger.warning(
                f"GitHub project has no detectable license: {request.github_url}"
            )
            raise HTTPException(
                status_code=404,
                detail="The GitHub project could not be found or has no detectable license",
            )

        logger.info(f"GitHub project license: {github_license}")

        # Step 5: Check compatibility for fine-tuning and inference
        # Per the spec: "for fine-tune + inference/generation"
        is_compatible, explanation = check_compatibility(
            model_license=model_license,
            github_license=github_license,
            usage_context="fine_tune_and_inference",
        )

        logger.info(f"License compatibility result: {is_compatible} - {explanation}")

        return is_compatible

    except HTTPException:
        # Re-raise HTTP exceptions as-is
        raise
    except Exception as e:
        logger.error(f"Unexpected error during license check: {e}", exc_info=True)
        raise HTTPException(
            status_code=502,
            detail=f"External license information could not be retrieved: {str(e)}",
        )


@router.get("/artifact/byName/{name}", response_model=List[ArtifactMetadata])
async def get_by_name(
    name: str, x_authorization: str = Header(None, alias="X-Authorization")
):
    """
    Get all artifacts with a specific name (NON-BASELINE)
    Multiple versions/IDs may exist
    """
    from ..services.artifact_service import search_artifacts

    logger.info(f"Getting artifacts by name: {name}")

    # Authentication check (placeholder - not enforced yet)
    if not x_authorization:
        logger.warning(f"Missing X-Authorization header for get by name: {name}")
        # Uncomment to enforce:
        # raise HTTPException(
        #     status_code=403,
        #     detail="Authentication failed due to invalid or missing AuthenticationToken"
        # )

    try:
        # Search for artifacts with this exact name
        # We use search_artifacts which supports filtering by name
        results, _ = await search_artifacts(name=name, limit=1000)

        if not results:
            logger.info(f"No artifacts found with name: {name}")
            raise HTTPException(status_code=404, detail="No such artifact")

        # Convert to ArtifactMetadata response model
        artifacts = [
            ArtifactMetadata(name=r["name"], id=r["id"], type=ArtifactType(r["type"]))
            for r in results
        ]

        logger.info(f"Found {len(artifacts)} artifacts with name: {name}")
        return artifacts

    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Failed to get artifacts by name {name}: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail=f"Internal server error: {str(e)}")


@router.get("/artifact/{artifact_type}/{id}/download")
async def download_artifact(
    artifact_type: ArtifactType,
    id: str,
    part: Optional[str] = Query(None, description="Download specific part: weights, datasets, or code"),
    x_authorization: str = Header(None, alias="X-Authorization"),
):
    """
    Download artifact (BASELINE)
    
    Downloads the full artifact package or a specific part (weights, datasets, code).
    The download path should be artifacts/download/{artifact_id} per user requirements.
    
    Args:
        artifact_type: Type of artifact (model, dataset, code)
        id: Artifact ID
        part: Optional part to download (weights, datasets, code)
        x_authorization: Authentication token
    
    Returns:
        File download response with the artifact ZIP/TAR file
    
    Status codes:
        200: File download started
        404: Artifact not found
        500: Download failed
    """
    from fastapi.responses import FileResponse, StreamingResponse
    from ..database import get_db
    from ..services.storage_adapter import get_from_storage, object_exists
    import os
    
    logger.info(f"Download request: type={artifact_type.value}, id={id}, part={part}")
    
    # Validate ID is an integer
    try:
        id_int = int(id)
    except ValueError:
        raise HTTPException(status_code=404, detail="Artifact ID must be an integer")
    
    # Authentication check (placeholder - not enforced yet)
    if not x_authorization:
        logger.warning(f"Missing X-Authorization header for download artifact {id}")
    
    try:
        # Query database for artifact
        with get_db() as conn:
            cursor = conn.cursor()
            cursor.execute(
                """
                SELECT id, name, version, type, url, s3_prefix, zip_key
                FROM artifacts
                WHERE id = ?
            """,
                (id_int,),
            )
            row = cursor.fetchone()
        
        if not row:
            logger.warning(f"Artifact not found for download: id={id}")
            raise HTTPException(status_code=404, detail="Artifact does not exist")
        
        artifact_id, name, version, stored_type, url, s3_prefix, zip_key = row
        
        # Validate required fields
        if not name:
            logger.error(f"Artifact {id} has no name in database")
            raise HTTPException(
                status_code=500, detail="Artifact data is corrupted (missing name)"
            )
        if not stored_type:
            logger.error(f"Artifact {id} has no type in database")
            raise HTTPException(
                status_code=500, detail="Artifact data is corrupted (missing type)"
            )
        
        # Validate artifact type matches
        if stored_type.lower() != artifact_type.value.lower():
            logger.warning(
                f"Type mismatch for download: requested={artifact_type.value}, "
                f"stored={stored_type} for id={id}"
            )
            raise HTTPException(status_code=404, detail="Artifact does not exist")
        
        # Check if zip_key exists
        if not zip_key:
            raise HTTPException(
                status_code=404,
                detail="Artifact download not available. The artifact may still be processing."
            )
        
        # Check if file exists in storage
        if not object_exists(zip_key):
            raise HTTPException(
                status_code=404,
                detail="Artifact file not found in storage. The download may still be in progress."
            )
        
        # Get file from storage
        try:
            file_content = get_from_storage(zip_key)
            
            # Determine filename
            filename = f"{name}.tar" if zip_key.endswith(".tar") else f"{name}.zip"
            
            # Return file as download
            from fastapi.responses import Response
            return Response(
                content=file_content,
                media_type="application/octet-stream",
                headers={
                    "Content-Disposition": f'attachment; filename="{filename}"',
                    "Content-Length": str(len(file_content))
                }
            )
        except Exception as e:
            logger.error(f"Failed to retrieve file from storage: {e}", exc_info=True)
            raise HTTPException(
                status_code=500,
                detail=f"Failed to retrieve artifact file: {str(e)}"
            )
    
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Unexpected error downloading artifact {id}: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail=f"Internal server error: {str(e)}")


@router.get(
    "/artifact/{artifact_type}/{id}/audit", response_model=List[ArtifactAuditEntry]
)
async def get_audit_trail(
    artifact_type: ArtifactType,
    id: int,
    x_authorization: str = Header(None, alias="X-Authorization"),
):
    """
    Get audit trail for artifact (NON-BASELINE, Security Track)
    Returns download history and other actions
    """
    # TODO: Validate authentication
    # TODO: Query audit_log table

    logger.info(f"Getting audit trail for artifact type={artifact_type}, id={id}")

    raise HTTPException(status_code=501, detail="Endpoint not yet implemented")
