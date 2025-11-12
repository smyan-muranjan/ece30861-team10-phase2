"""
ZIP Service
Creates downloadable ZIP files from storage artifacts (S3 or local)
Automatically switches based on USE_LOCAL_STORAGE flag
"""
import zipfile
import io
import logging
from typing import Dict
import os
from pathlib import Path

logger = logging.getLogger(__name__)

# Check storage mode
USE_LOCAL_STORAGE = os.environ.get("USE_LOCAL_STORAGE", "false").lower() == "true"

if USE_LOCAL_STORAGE:
    LOCAL_STORAGE_DIR = os.environ.get("LOCAL_STORAGE_DIR", "./local_storage")
    
    async def create_zip_from_storage(storage_prefix: str, zip_key: str) -> Dict[str, any]:
        """Create ZIP from local storage files"""
        try:
            logger.info(f"📦 Creating ZIP from local storage: {storage_prefix} -> {zip_key}")
            
            source_path = os.path.join(LOCAL_STORAGE_DIR, storage_prefix)
            zip_path = os.path.join(LOCAL_STORAGE_DIR, zip_key)
            
            # Create parent directory for ZIP
            Path(zip_path).parent.mkdir(parents=True, exist_ok=True)
            
            file_count = 0
            total_original_size = 0
            
            with zipfile.ZipFile(zip_path, 'w', zipfile.ZIP_DEFLATED) as zip_file:
                # Walk through all files
                for root, _, files in os.walk(source_path):
                    for file in files:
                        file_path = os.path.join(root, file)
                        # Calculate relative path for archive
                        arcname = os.path.relpath(file_path, source_path)
                        
                        zip_file.write(file_path, arcname)
                        file_count += 1
                        total_original_size += os.path.getsize(file_path)
            
            zip_size = os.path.getsize(zip_path)
            
            logger.info(f"✅ ZIP created: {file_count} files, "
                       f"original={total_original_size / 1024 / 1024:.2f} MB, "
                       f"zipped={zip_size / 1024 / 1024:.2f} MB")
            
            return {
                'zip_key': zip_key,
                'file_count': file_count,
                'zip_size_bytes': zip_size,
                'original_size_bytes': total_original_size,
                'zip_path': zip_path
            }
            
        except Exception as e:
            logger.error(f"Failed to create ZIP from local storage: {e}", exc_info=True)
            raise

else:
    import boto3
    
    S3_BUCKET = os.environ.get("AWS_BUCKET", "ece461-p2-registry")
    S3_REGION = os.environ.get("AWS_REGION", "us-east-1")
    
    def get_s3_client():
        """Get boto3 S3 client"""
        return boto3.client('s3', region_name=S3_REGION)
    
    async def create_zip_from_storage(storage_prefix: str, zip_key: str) -> Dict[str, any]:
        """Create ZIP from S3 files"""
        try:
            s3_client = get_s3_client()
            
            logger.info(f"☁️  Creating ZIP from s3://{S3_BUCKET}/{storage_prefix} -> {zip_key}")
            
            # List all objects under the prefix
            paginator = s3_client.get_paginator('list_objects_v2')
            
            # Create ZIP in memory
            zip_buffer = io.BytesIO()
            
            with zipfile.ZipFile(zip_buffer, 'w', zipfile.ZIP_DEFLATED) as zip_file:
                file_count = 0
                total_original_size = 0
                
                for page in paginator.paginate(Bucket=S3_BUCKET, Prefix=storage_prefix):
                    if 'Contents' not in page:
                        logger.warning(f"No files found in s3://{S3_BUCKET}/{storage_prefix}")
                        break
                    
                    for obj in page['Contents']:
                        s3_key = obj['Key']
                        file_size = obj['Size']
                        
                        # Skip directory markers and empty files
                        if s3_key == storage_prefix or s3_key.endswith('/') or file_size == 0:
                            continue
                        
                        # Calculate relative path for ZIP (remove prefix)
                        relative_path = s3_key[len(storage_prefix):].lstrip('/')
                        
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
            logger.error(f"Failed to create ZIP from S3: {e}", exc_info=True)
            raise


# Legacy function name for backwards compatibility
async def create_zip_from_s3(s3_prefix: str, zip_key: str) -> Dict[str, any]:
    """Legacy function - redirects to create_zip_from_storage"""
    return await create_zip_from_storage(s3_prefix, zip_key)
