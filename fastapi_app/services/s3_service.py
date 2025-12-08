"""
S3 Service for artifact storage
Handles upload, download, and ZIP operations with S3
"""

import logging
import os
from typing import Any, Dict, List, Optional

import boto3
from botocore.config import Config
from botocore.exceptions import ClientError

logger = logging.getLogger(__name__)

# S3 Configuration
S3_BUCKET = os.environ.get("AWS_BUCKET", "ece461-p2-registry")
S3_REGION = os.environ.get("AWS_REGION", "us-east-1")

# Global S3 Client with increased connection pool
_s3_client = None


def get_s3_client():
    """Get or create global boto3 S3 client with optimized connection pool"""
    global _s3_client
    if _s3_client is None:
        config = Config(
            max_pool_connections=100,  # Increase pool size for concurrent downloads
            retries={"max_attempts": 3, "mode": "standard"},
        )
        _s3_client = boto3.client("s3", region_name=S3_REGION, config=config)
    return _s3_client


def generate_presigned_download_url(zip_key: str, expiration: int = 3600) -> str:
    """
    Generate a presigned URL for downloading a ZIP file from S3

    Args:
        zip_key: S3 key for the ZIP file (e.g., "downloads/artifact-123.zip")
        expiration: URL expiration time in seconds (default 1 hour)

    Returns:
        Pre-signed URL string
    """
    try:
        s3_client = get_s3_client()
        url = s3_client.generate_presigned_url(
            "get_object",
            Params={"Bucket": S3_BUCKET, "Key": zip_key},
            ExpiresIn=expiration,
        )
        logger.info(f"Generated presigned URL for {zip_key}")
        return url
    except ClientError as e:
        logger.error(f"Failed to generate presigned URL for {zip_key}: {e}")
        raise


async def check_s3_object_exists(key: str) -> bool:
    """
    Check if an S3 object exists

    Args:
        key: S3 object key

    Returns:
        True if object exists, False otherwise
    """
    try:
        s3_client = get_s3_client()
        s3_client.head_object(Bucket=S3_BUCKET, Key=key)
        return True
    except ClientError as e:
        if e.response["Error"]["Code"] == "404":
            return False
        raise


async def get_s3_object_size(key: str) -> Optional[int]:
    """
    Get the size of an S3 object in bytes

    Args:
        key: S3 object key

    Returns:
        Size in bytes, or None if object doesn't exist
    """
    try:
        s3_client = get_s3_client()
        response = s3_client.head_object(Bucket=S3_BUCKET, Key=key)
        return response["ContentLength"]
    except ClientError as e:
        if e.response["Error"]["Code"] == "404":
            return None
        logger.error(f"Failed to get size for {key}: {e}")
        raise


async def list_s3_objects(prefix: str) -> List[Dict[str, Any]]:
    """
    List all objects under a prefix in S3

    Args:
        prefix: S3 prefix to list (e.g., "model/bert-base-uncased/hf/")

    Returns:
        List of objects with 'Key' and 'Size' fields
    """
    try:
        s3_client = get_s3_client()
        objects = []
        paginator = s3_client.get_paginator("list_objects_v2")

        for page in paginator.paginate(Bucket=S3_BUCKET, Prefix=prefix):
            if "Contents" in page:
                objects.extend(page["Contents"])

        logger.info(f"Found {len(objects)} objects under prefix: {prefix}")
        return objects
    except ClientError as e:
        logger.error(f"Failed to list objects under {prefix}: {e}")
        raise


async def delete_s3_objects(keys: List[str]) -> int:
    """
    Delete multiple objects from S3

    Args:
        keys: List of S3 keys to delete

    Returns:
        Number of objects deleted
    """
    if not keys:
        return 0

    try:
        s3_client = get_s3_client()
        objects_to_delete = [{"Key": key} for key in keys]

        response = s3_client.delete_objects(
            Bucket=S3_BUCKET, Delete={"Objects": objects_to_delete}
        )

        deleted_count = len(response.get("Deleted", []))
        logger.info(f"Deleted {deleted_count} objects from S3")
        return deleted_count
    except ClientError as e:
        logger.error(f"Failed to delete objects: {e}")
        raise


async def calculate_prefix_size(prefix: str) -> Dict[str, Any]:
    """
    Calculate total size and file count for all objects under a prefix

    Args:
        prefix: S3 prefix

    Returns:
        Dictionary with 'total_bytes', 'file_count', and 'files' list
    """
    objects = await list_s3_objects(prefix)

    total_bytes = sum(obj.get("Size", 0) for obj in objects)
    file_count = len(objects)
    files = [{"key": obj["Key"], "size": obj.get("Size", 0)} for obj in objects]

    return {"total_bytes": total_bytes, "file_count": file_count, "files": files}
