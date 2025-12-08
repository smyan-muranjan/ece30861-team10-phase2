"""
Ingestion Service
Orchestrates the creation/ingestion of artifacts.
"""

import logging
from typing import Optional

from fastapi import HTTPException

from ..models import Artifact, ArtifactData, ArtifactMetadata, ArtifactType
from ..services import (
    artifact_service,
    lineage_service,
    rating_service,
    storage_adapter,
    zip_service,
)
from ..services.download_service import download_artifact_to_s3

logger = logging.getLogger(__name__)


async def ingest_artifact(
    url: str, artifact_type: ArtifactType, name_override: Optional[str] = None
) -> Artifact:
    """
    Full ingestion flow:
    1. Extract metadata
    2. Check existence
    3. Rate (if model)
    4. Download
    5. Zip
    6. Update DB
    7. Lineage
    """
    try:
        # Step 1: Extract metadata from URL
        logger.info(f"Ingesting artifact type={artifact_type.value}, url={url}")

        (
            category,
            extracted_name,
            version,
            ctx,
        ) = await rating_service.get_artifact_metadata(
            url, expected_category=artifact_type.value
        )

        # Default name to extracted name
        name = extracted_name

        # Override name if provided
        if name_override:
            logger.info(f"Overriding artifact name with provided name: {name_override}")
            name = name_override

        # Validate artifact type matches detected category
        if artifact_type.value.upper() != category.upper():
            raise HTTPException(
                status_code=400,
                detail=f"Artifact type mismatch: path={artifact_type.value}, detected={category}",
            )

        # Step 2: Check if artifact already exists
        existing_id = await artifact_service.check_artifact_exists(
            name, version, category
        )
        if existing_id:
            raise HTTPException(
                status_code=409, detail=f"Artifact already exists with ID {existing_id}"
            )

        # Generate storage paths using EXTRACTED name to preserve S3 structure
        # (Or should we use the name? The original code used extracted_name for s3_prefix)
        s3_prefix = f"{category.lower()}/{extracted_name}/{version}"

        # Step 3: Create temporary DB entry for rating
        artifact_id = await artifact_service.create_artifact(
            url=url,
            category=category,
            name=name,
            version=version,
            s3_prefix=None,  # Will be set after upload
        )

        # New design: Mirror S3 structure in downloads/ and use generic name
        zip_key = f"downloads/{s3_prefix}/archive.tar"

        # Step 4: Only rate MODELS before uploading
        if category.upper() == "MODEL":
            logger.info("MODEL artifact - rating before upload")

            try:
                # Pass the context to avoid rebuilding it
                (
                    scores,
                    net_score,
                    passes_threshold,
                    latencies,
                ) = await rating_service.rate_artifact(
                    url=url,
                    resource_id=artifact_id,
                    category=category,
                    ctx=ctx,  # Reuse context from metadata extraction
                )
            except Exception as e:
                # Rating failed - delete artifact and return error
                await artifact_service.delete_artifact(artifact_id)
                raise HTTPException(
                    status_code=400, detail=f"Failed to rate artifact: {str(e)}"
                )

            # Check if rating passes threshold
            if not passes_threshold:
                await artifact_service.delete_artifact(artifact_id)
                raise HTTPException(
                    status_code=424,
                    detail=f"Artifact rating below threshold (net_score={net_score:.3f}). "
                    f"All metrics must be >= 0.5",
                )

            # Merge scores and latencies for saving
            combined_scores = {**scores, **latencies}

            # Save rating to database
            await artifact_service.save_rating(
                artifact_id, combined_scores, net_score, name, category
            )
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
            metadata = {"file_count": len(existing_files)}
        else:
            metadata = await download_artifact_to_s3(url, s3_prefix)
            logger.info(f"Downloaded {metadata.get('file_count', 0)} files to storage")

        # Step 6: Create ZIP (TAR) file
        logger.info(f"Creating archive file: {zip_key}")

        # Check if archive already exists
        if storage_adapter.object_exists(zip_key):
            logger.info(f"Archive already exists at {zip_key}. Skipping creation.")
        else:
            # Optimization: For Kaggle datasets, check if a pre-made ZIP exists
            kaggle_premade_zip = f"downloads/{name}.zip"
            if "kaggle.com" in url and storage_adapter.object_exists(
                kaggle_premade_zip
            ):
                logger.info(
                    f"Found pre-made Kaggle ZIP at {kaggle_premade_zip}. Using it."
                )
                zip_key = kaggle_premade_zip
            else:
                await zip_service.create_zip_from_storage(s3_prefix, zip_key)

        # Step 7: Update database with storage info
        await artifact_service.update_artifact(
            artifact_id=artifact_id, url=url, s3_prefix=s3_prefix, zip_key=zip_key
        )

        # Step 7.5: Build lineage graph (for models)
        if category.upper() == "MODEL":
            try:
                logger.info(f"Building lineage graph for artifact {artifact_id}")
                await lineage_service.build_lineage_graph(
                    artifact_id, readme_content=ctx.readme_text
                )
            except Exception as e:
                logger.warning(f"Failed to build lineage graph: {e}")

        # Step 8: Generate download URL and return
        download_url = storage_adapter.generate_download_url(zip_key)
        logger.info(f"Artifact {artifact_id} created successfully with download URL")

        return Artifact(
            metadata=ArtifactMetadata(
                name=name, id=artifact_id, type=ArtifactType(category.lower())
            ),
            data=ArtifactData(
                url=url, download_url=download_url, JSProgram=None, name=name
            ),
        )

    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Unexpected error creating artifact: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail=f"Internal server error: {str(e)}")


async def ingest_dummy_artifact(url: str, name: str, version: str = "v1") -> Artifact:
    """
    Simplified ingestion for performance testing (dummy artifacts).
    1. Mock metadata
    2. Check existence
    3. Create DB entry
    4. Mock scores
    5. Fake S3 download (create text file)
    6. Create ZIP
    7. Update DB
    8. Generate URL
    """
    try:
        category = "model"

        # Step 2: Check existence
        existing_id = await artifact_service.check_artifact_exists(
            name, version, category
        )
        if existing_id:
            # If exists, return it (idempotency for test setup)
            logger.info(f"Dummy artifact {name} already exists.")
            # We need to fetch it to return proper object
            existing = await artifact_service.get_artifact_by_id(existing_id)
            if existing:
                download_url = (
                    storage_adapter.generate_download_url(existing["zip_key"])
                    if existing["zip_key"]
                    else None
                )
                return Artifact(
                    metadata=ArtifactMetadata(
                        name=name, id=existing_id, type=ArtifactType.model
                    ),
                    data=ArtifactData(
                        url=url, download_url=download_url, JSProgram=None, name=name
                    ),
                )

        # Step 3: Create DB entry
        artifact_id = await artifact_service.create_artifact(
            url=url, category=category, name=name, version=version, s3_prefix=None
        )

        # Step 4: Mock scores
        scores = {
            "NetScore": 1.0,
            "RampUpTime": 1.0,
            "BusFactor": 1.0,
            "PerformanceClaims": 1.0,
            "License": 1.0,
            "DatasetAvailability": 1.0,
            "DatasetQuality": 1.0,
            "CodeQuality": 1.0,
            "Reproducibility": 1.0,
            "Reviewedness": 1.0,
            "Treescore": 1.0,
            "Size": 100.0,  # Dummy size
            "size_score": {
                "raspberry_pi": 1.0,
                "jetson_nano": 1.0,
                "desktop_pc": 1.0,
                "aws_server": 1.0,
            },
        }
        await artifact_service.save_rating(
            artifact_id, scores, net_score=1.0, name=name, category=category
        )

        # Step 5: Fake S3 download (create text file)
        s3_prefix = f"{category.lower()}/{name}/{version}"

        dummy_content = f"This is a dummy model file for {name}".encode("utf-8")
        dest_key = f"{s3_prefix}/dummy_model.txt"

        storage_adapter.save_to_storage(dest_key, dummy_content)

        # Step 6: Create ZIP
        zip_key = f"downloads/{s3_prefix}/archive.tar"
        await zip_service.create_zip_from_storage(s3_prefix, zip_key)

        # Step 7: Update DB
        await artifact_service.update_artifact(
            artifact_id=artifact_id, url=url, s3_prefix=s3_prefix, zip_key=zip_key
        )

        # Step 8: Generate URL
        download_url = storage_adapter.generate_download_url(zip_key)

        return Artifact(
            metadata=ArtifactMetadata(
                name=name, id=artifact_id, type=ArtifactType(category.lower())
            ),
            data=ArtifactData(
                url=url, download_url=download_url, JSProgram=None, name=name
            ),
        )

    except Exception as e:
        logger.error(f"Failed to ingest dummy artifact {name}: {e}", exc_info=True)
        raise HTTPException(status_code=500, detail=str(e))
