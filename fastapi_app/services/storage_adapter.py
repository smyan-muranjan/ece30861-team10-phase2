"""
Storage Adapter
Automatically switches between S3 and local storage based on configuration
"""

import logging
import os

logger = logging.getLogger(__name__)

# Check if we should use local storage
USE_LOCAL_STORAGE = os.environ.get("USE_LOCAL_STORAGE", "false").lower() == "true"

if USE_LOCAL_STORAGE:
    logger.info("🏠 Using LOCAL STORAGE for development (no S3 required)")
    from . import local_storage_service as storage

    # Create wrapper functions for consistent interface
    def save_to_storage(key: str, content: bytes) -> None:
        """Save file to storage"""
        storage.save_file(key, content)

    def get_from_storage(key: str) -> bytes:
        """Get file from storage"""
        return storage.get_file(key)

    def delete_from_storage(key: str) -> None:
        """Delete file from storage"""
        storage.delete_file(key)

    async def list_objects(prefix: str) -> list:
        """List objects under prefix (normalized to match S3 format)"""
        files = storage.list_files(prefix)
        # Convert to S3-like format: [{"Key": "path/to/file"}, ...]
        return [{"Key": f} for f in files]

    async def delete_objects(prefix: str) -> int:
        """Delete all objects under prefix"""
        return storage.delete_prefix(prefix)

    async def calculate_size(prefix: str) -> int:
        """Calculate total size of objects under prefix"""
        return storage.calculate_prefix_size(prefix)

    def generate_download_url(key: str, expiration: int = 3600) -> str:
        """Generate download URL"""
        return storage.generate_download_url(key, expiration)

    def object_exists(key: str) -> bool:
        """Check if object exists"""
        return storage.file_exists(key)

else:
    logger.info("☁️  Using S3 STORAGE for production")
    import boto3

    from . import s3_service

    S3_BUCKET = os.environ.get("AWS_BUCKET", "ece461-p2-registry")
    S3_REGION = os.environ.get("AWS_REGION", "us-east-1")

    def _get_s3_client():
        """Get boto3 S3 client"""
        return boto3.client("s3", region_name=S3_REGION)

    def save_to_storage(key: str, content: bytes) -> None:
        """Save file to S3"""
        s3_client = _get_s3_client()
        s3_client.put_object(Bucket=S3_BUCKET, Key=key, Body=content)
        logger.info(f"Saved to S3: s3://{S3_BUCKET}/{key}")

    def get_from_storage(key: str) -> bytes:
        """Get file from S3"""
        s3_client = _get_s3_client()
        response = s3_client.get_object(Bucket=S3_BUCKET, Key=key)
        return response["Body"].read()

    def delete_from_storage(key: str) -> None:
        """Delete file from S3"""
        s3_client = _get_s3_client()
        s3_client.delete_object(Bucket=S3_BUCKET, Key=key)
        logger.info(f"Deleted from S3: s3://{S3_BUCKET}/{key}")

    async def list_objects(prefix: str) -> list:
        """List S3 objects under prefix"""
        return await s3_service.list_s3_objects(prefix)

    async def delete_objects(prefix: str) -> int:
        """Delete all S3 objects under prefix - note: takes list of keys"""
        # Get all keys under prefix first
        objects = await s3_service.list_s3_objects(prefix)
        keys = [obj["Key"] for obj in objects]
        if not keys:
            return 0
        return await s3_service.delete_s3_objects(keys)

    async def calculate_size(prefix: str) -> int:
        """Calculate total size of S3 objects under prefix"""
        result = await s3_service.calculate_prefix_size(prefix)
        return result.get("total_bytes", 0)

    def generate_download_url(key: str, expiration: int = 3600) -> str:
        """Generate presigned S3 download URL"""
        return s3_service.generate_presigned_download_url(key, expiration)

    def object_exists(key: str) -> bool:
        """Check if S3 object exists"""
        s3_client = _get_s3_client()
        try:
            s3_client.head_object(Bucket=S3_BUCKET, Key=key)
            return True
        except Exception as e:
            logger.error(f"S3 head_object error: {e}")
            return False


# Export storage mode for other modules to check
STORAGE_MODE = "local" if USE_LOCAL_STORAGE else "s3"
STORAGE_LOCATION = (
    os.environ.get("LOCAL_STORAGE_DIR", "./local_storage")
    if USE_LOCAL_STORAGE
    else f"s3://{os.environ.get('AWS_BUCKET', 'ece461-p2-registry')}"
)
