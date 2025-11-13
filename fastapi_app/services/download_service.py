"""
Download Service
Handles downloading artifacts from GitHub/HuggingFace to storage (S3 or local)
Automatically switches between S3 and local storage based on USE_LOCAL_STORAGE flag
"""

import logging
import os
from typing import Any, Dict

logger = logging.getLogger(__name__)

# Check storage mode
USE_LOCAL_STORAGE = os.environ.get("USE_LOCAL_STORAGE", "false").lower() == "true"

if USE_LOCAL_STORAGE:
    # Local development mode - download to local disk
    from .local_download_service import download_artifact_to_local

    async def download_artifact_to_storage(
        url: str, storage_prefix: str
    ) -> Dict[str, Any]:
        """Download artifact to local storage"""
        logger.info(f"📁 Downloading artifact to LOCAL storage: {url}")
        return download_artifact_to_local(url, storage_prefix)

else:
    # Production mode - download to S3
    import importlib.util
    import sys

    S3_BUCKET = os.environ.get("AWS_BUCKET", "ece461-p2-registry")

    # Import download_to_s3_streaming directly from file to avoid __init__.py import issues
    download_helper_path = os.path.join(
        os.path.dirname(__file__),
        "..",
        "..",
        "lambdas",
        "artifactUpload",
        "download_helper.py",
    )
    
    # Add the lambda directory to sys.path so download_helper can import s3_streaming
    lambda_dir = os.path.dirname(download_helper_path)
    if lambda_dir not in sys.path:
        sys.path.insert(0, lambda_dir)
    
    spec = importlib.util.spec_from_file_location(
        "download_helper", download_helper_path
    )
    if spec is None or spec.loader is None:
        raise ImportError(f"Cannot load module from {download_helper_path}")
    download_helper = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(download_helper)
    download_to_s3_streaming = download_helper.download_to_s3_streaming

    async def download_artifact_to_storage(
        url: str, storage_prefix: str
    ) -> Dict[str, Any]:
        """Download artifact to S3"""
        logger.info(f"☁️  Downloading artifact to S3: {url}")
        return download_to_s3_streaming(url, S3_BUCKET, storage_prefix)


# Legacy function name for backwards compatibility
async def download_artifact_to_s3(url: str, s3_prefix: str) -> Dict[str, Any]:
    """
    Legacy function name - redirects to download_artifact_to_storage

    Args:
        url: GitHub or HuggingFace URL
        s3_prefix: Storage prefix (works for both S3 and local)

    Returns:
        Dictionary with download metadata
    """
    return await download_artifact_to_storage(url, s3_prefix)
    """
    Download an artifact from GitHub or HuggingFace and upload to S3

    This function reuses the existing Lambda download logic which:
    - Detects if URL is GitHub or HuggingFace
    - Downloads files
    - Streams them directly to S3 (no local storage needed)
    - Returns metadata about the download

    Args:
        url: GitHub or HuggingFace URL
        s3_prefix: S3 prefix for storage (e.g., "model/bert-base/hf")

    Returns:
        Dictionary containing:
            - content_size_bytes: Total size uploaded
            - file_count: Number of files uploaded
            - is_github: Boolean
            - is_huggingface: Boolean
            - uploaded_keys: List of S3 keys uploaded

    Raises:
        Exception if download/upload fails
    """
    try:
        logger.info(f"Downloading artifact from {url} to s3://{S3_BUCKET}/{s3_prefix}")

        # Call existing Lambda download function
        # This handles GitHub and HuggingFace automatically
        download_metadata = download_to_s3_streaming(url, S3_BUCKET, s3_prefix)

        logger.info(
            f"Successfully uploaded {download_metadata.get('file_count', 0)} files "
            f"({download_metadata.get('content_size_bytes', 0)} bytes) to S3"
        )

        return download_metadata

    except Exception as e:
        logger.error(f"Failed to download/upload artifact: {e}", exc_info=True)
        raise
