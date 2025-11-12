"""
ZIP Service
Creates downloadable ZIP files from S3 artifacts
Reuses logic from lambdas/artifactZip/app.py
"""
import boto3
import zipfile
import io
import logging
from typing import Dict
import os

logger = logging.getLogger(__name__)

# S3 Configuration
S3_BUCKET = os.environ.get("AWS_BUCKET", "ece461-p2-registry")
S3_REGION = os.environ.get("AWS_REGION", "us-east-1")


def get_s3_client():
    """Get boto3 S3 client"""
    return boto3.client('s3', region_name=S3_REGION)


async def create_zip_from_s3(s3_prefix: str, zip_key: str) -> Dict[str, any]:
    """
    Create a ZIP file from all files under an S3 prefix
    
    This reuses the Lambda ZIP creation logic:
    - Lists all objects under the prefix
    - Downloads each object
    - Adds to ZIP with relative paths
    - Uploads ZIP back to S3
    
    Args:
        s3_prefix: S3 prefix containing artifact files (e.g., "model/bert-base/hf/")
        zip_key: S3 key for the output ZIP (e.g., "downloads/artifact-123.zip")
        
    Returns:
        Dictionary with:
            - zip_key: S3 key where ZIP was uploaded
            - file_count: Number of files in ZIP
            - zip_size_bytes: Size of created ZIP
            
    Raises:
        Exception if ZIP creation fails
    """
    try:
        s3_client = get_s3_client()
        
        logger.info(f"Creating ZIP from s3://{S3_BUCKET}/{s3_prefix} -> {zip_key}")
        
        # List all objects under the prefix
        paginator = s3_client.get_paginator('list_objects_v2')
        
        # Create ZIP in memory
        zip_buffer = io.BytesIO()
        
        with zipfile.ZipFile(zip_buffer, 'w', zipfile.ZIP_DEFLATED) as zip_file:
            file_count = 0
            total_original_size = 0
            
            for page in paginator.paginate(Bucket=S3_BUCKET, Prefix=s3_prefix):
                if 'Contents' not in page:
                    logger.warning(f"No files found in s3://{S3_BUCKET}/{s3_prefix}")
                    break
                
                for obj in page['Contents']:
                    s3_key = obj['Key']
                    file_size = obj['Size']
                    
                    # Skip directory markers and empty files
                    if s3_key == s3_prefix or s3_key.endswith('/') or file_size == 0:
                        continue
                    
                    # Calculate relative path for ZIP (remove prefix)
                    relative_path = s3_key[len(s3_prefix):].lstrip('/')
                    
                    logger.info(f"Adding to ZIP: {s3_key} ({file_size / 1024 / 1024:.2f} MB)")
                    
                    # Download file from S3
                    response = s3_client.get_object(Bucket=S3_BUCKET, Key=s3_key)
                    file_content = response['Body'].read()
                    
                    # Add to ZIP
                    zip_file.writestr(relative_path, file_content)
                    
                    file_count += 1
                    total_original_size += file_size
        
        # Get ZIP size
        zip_size = zip_buffer.tell()
        
        logger.info(f"ZIP created: {file_count} files, "
                   f"original={total_original_size / 1024 / 1024:.2f} MB, "
                   f"zipped={zip_size / 1024 / 1024:.2f} MB")
        
        # Upload ZIP to S3
        zip_buffer.seek(0)
        s3_client.put_object(
            Bucket=S3_BUCKET,
            Key=zip_key,
            Body=zip_buffer.getvalue(),
            ContentType='application/zip'
        )
        
        logger.info(f"ZIP uploaded to s3://{S3_BUCKET}/{zip_key}")
        
        return {
            'zip_key': zip_key,
            'file_count': file_count,
            'zip_size_bytes': zip_size,
            'original_size_bytes': total_original_size
        }
        
    except Exception as e:
        logger.error(f"Failed to create ZIP: {e}", exc_info=True)
        raise
