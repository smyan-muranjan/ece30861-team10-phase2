"""
Download Service
Handles downloading artifacts from GitHub/HuggingFace and uploading to S3
Reuses existing Lambda download logic
"""
import sys
import os
import logging
from typing import Dict

# Add parent directory to path to import from lambdas/
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', '..'))

from lambdas.artifactUpload.download_helper import download_to_s3_streaming

logger = logging.getLogger(__name__)

# S3 Configuration
S3_BUCKET = os.environ.get("AWS_BUCKET", "ece461-p2-registry")


async def download_artifact_to_s3(url: str, s3_prefix: str) -> Dict[str, any]:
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
        
        logger.info(f"Successfully uploaded {download_metadata.get('file_count', 0)} files "
                   f"({download_metadata.get('content_size_bytes', 0)} bytes) to S3")
        
        return download_metadata
        
    except Exception as e:
        logger.error(f"Failed to download/upload artifact: {e}", exc_info=True)
        raise
