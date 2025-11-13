"""
ZIP Service - Optimized for Speed
Creates downloadable ZIP files from storage artifacts (S3 or local)
Uses ZIP_STORED (no compression) for maximum speed since ML models don't compress well.
"""
import zipfile
import io
import logging
from typing import Dict
import os
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor, as_completed
import time

logger = logging.getLogger(__name__)

# Use ZIP_STORED (no compression) for speed
# Model files (weights, tensors) don't compress well anyway
COMPRESSION_METHOD = zipfile.ZIP_STORED

# Reduced workers for t3.large (2 vCPUs) to handle concurrent requests
# No compression = I/O bound, not CPU bound, so 4 workers is plenty
MAX_WORKERS = 4

# Check storage mode
USE_LOCAL_STORAGE = os.environ.get("USE_LOCAL_STORAGE", "false").lower() == "true"

if USE_LOCAL_STORAGE:
    LOCAL_STORAGE_DIR = os.environ.get("LOCAL_STORAGE_DIR", "./local_storage")
    
    async def create_zip_from_storage(storage_prefix: str, zip_key: str) -> Dict[str, any]:
        """Create ZIP from local storage files (no compression for speed)"""
        try:
            start_time = time.time()
            logger.info(f"📦 Creating ZIP from local storage: {storage_prefix} -> {zip_key}")
            
            source_path = os.path.join(LOCAL_STORAGE_DIR, storage_prefix)
            zip_path = os.path.join(LOCAL_STORAGE_DIR, zip_key)
            
            # Skip if ZIP already exists (caching)
            if os.path.exists(zip_path):
                zip_size = os.path.getsize(zip_path)
                logger.info(f"✅ ZIP already exists (cache hit): {zip_path} ({zip_size / 1024 / 1024:.1f} MB)")
                
                # Count files for metadata
                file_count = 0
                total_original_size = 0
                for root, _, files in os.walk(source_path):
                    file_count += len(files)
                    for file in files:
                        total_original_size += os.path.getsize(os.path.join(root, file))
                
                return {
                    'zip_key': zip_key,
                    'file_count': file_count,
                    'zip_size_bytes': zip_size,
                    'original_size_bytes': total_original_size,
                    'zip_path': zip_path,
                    'compression_time_seconds': 0.0,
                    'cached': True
                }
            
            # Create parent directory for ZIP
            Path(zip_path).parent.mkdir(parents=True, exist_ok=True)
            
            # Collect all files
            files_to_zip = []
            total_original_size = 0
            
            for root, _, files in os.walk(source_path):
                for file in files:
                    file_path = os.path.join(root, file)
                    arcname = os.path.relpath(file_path, source_path)
                    file_size = os.path.getsize(file_path)
                    files_to_zip.append((file_path, arcname, file_size))
                    total_original_size += file_size
            
            file_count = len(files_to_zip)
            logger.info(f"Found {file_count} files ({total_original_size / 1024 / 1024:.1f} MB)")
            
            # Create ZIP with no compression (STORED mode)
            with zipfile.ZipFile(zip_path, 'w', COMPRESSION_METHOD) as zip_file:
                for file_path, arcname, _ in files_to_zip:
                    zip_file.write(file_path, arcname)
            
            zip_size = os.path.getsize(zip_path)
            elapsed_time = time.time() - start_time
            
            logger.info(f"✅ ZIP created in {elapsed_time:.2f}s: "
                       f"{file_count} files, "
                       f"original={total_original_size / 1024 / 1024:.1f} MB, "
                       f"zipped={zip_size / 1024 / 1024:.1f} MB "
                       f"(no compression)")
            
            return {
                'zip_key': zip_key,
                'file_count': file_count,
                'zip_size_bytes': zip_size,
                'original_size_bytes': total_original_size,
                'zip_path': zip_path,
                'compression_time_seconds': elapsed_time
            }
            
        except Exception as e:
            logger.error(f"Failed to create ZIP from local storage: {e}", exc_info=True)
            raise

else:
    import boto3
    from concurrent.futures import ThreadPoolExecutor, as_completed
    
    S3_BUCKET = os.environ.get("AWS_BUCKET", "ece461-p2-registry")
    S3_REGION = os.environ.get("AWS_REGION", "us-east-1")
    
    def get_s3_client():
        """Get boto3 S3 client"""
        return boto3.client('s3', region_name=S3_REGION)
    
    def download_s3_file(s3_client, bucket: str, key: str) -> tuple[str, bytes, int]:
        """Download a single file from S3 - used for parallel downloads"""
        try:
            response = s3_client.get_object(Bucket=bucket, Key=key)
            content = response['Body'].read()
            size = len(content)
            return (key, content, size)
        except Exception as e:
            logger.error(f"Failed to download {key} from S3: {e}")
            raise
    
    async def create_zip_from_storage(storage_prefix: str, zip_key: str) -> Dict[str, any]:
        """
        Create ZIP from S3 files (no compression for speed)
        
        Uses parallel downloads (MAX_WORKERS=8) for speed
        """
        start_time = time.time()
        
        try:
            s3_client = get_s3_client()
            
            logger.info(f"☁️  Creating ZIP from s3://{S3_BUCKET}/{storage_prefix} -> {zip_key}")
            
            # Step 1: Collect all file keys
            collect_start = time.time()
            paginator = s3_client.get_paginator('list_objects_v2')
            file_objects = []
            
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
                    
                    file_objects.append((s3_key, file_size))
            
            collect_time = time.time() - collect_start
            logger.info(f"Collected {len(file_objects)} files in {collect_time:.2f}s")
            
            if not file_objects:
                raise ValueError(f"No files found in s3://{S3_BUCKET}/{storage_prefix}")
            
            # Step 2: Download files in parallel
            download_start = time.time()
            downloaded_files = []
            total_original_size = 0
            
            with ThreadPoolExecutor(max_workers=MAX_WORKERS) as executor:
                # Submit all download tasks
                future_to_key = {
                    executor.submit(download_s3_file, s3_client, S3_BUCKET, key): (key, size)
                    for key, size in file_objects
                }
                
                # Collect results as they complete
                for future in as_completed(future_to_key):
                    key, expected_size = future_to_key[future]
                    try:
                        s3_key, content, actual_size = future.result()
                        downloaded_files.append((s3_key, content))
                        total_original_size += actual_size
                        logger.info(f"Downloaded {s3_key} ({actual_size / 1024 / 1024:.2f} MB)")
                    except Exception as e:
                        logger.error(f"Failed to download {key}: {e}")
                        raise
            
            download_time = time.time() - download_start
            logger.info(f"Downloaded {len(downloaded_files)} files in {download_time:.2f}s "
                       f"({total_original_size / 1024 / 1024:.1f} MB)")
            
            # Step 3: Create ZIP with no compression
            zip_start = time.time()
            zip_buffer = io.BytesIO()
            
            with zipfile.ZipFile(zip_buffer, 'w', COMPRESSION_METHOD) as zip_file:
                for s3_key, content in downloaded_files:
                    # Calculate relative path for ZIP (remove prefix)
                    relative_path = s3_key[len(storage_prefix):].lstrip('/')
                    zip_file.writestr(relative_path, content)
            
            zip_size = zip_buffer.tell()
            zip_time = time.time() - zip_start
            
            logger.info(f"ZIP created in {zip_time:.2f}s: {len(downloaded_files)} files, "
                       f"original={total_original_size / 1024 / 1024:.1f} MB, "
                       f"zipped={zip_size / 1024 / 1024:.1f} MB "
                       f"(no compression)")
            
            # Step 4: Upload ZIP to S3
            upload_start = time.time()
            zip_buffer.seek(0)
            s3_client.put_object(
                Bucket=S3_BUCKET,
                Key=zip_key,
                Body=zip_buffer.getvalue(),
                ContentType='application/zip'
            )
            upload_time = time.time() - upload_start
            
            total_time = time.time() - start_time
            logger.info(f"ZIP uploaded to s3://{S3_BUCKET}/{zip_key} in {upload_time:.2f}s "
                       f"(total: {total_time:.2f}s)")
            
            return {
                'zip_key': zip_key,
                'file_count': len(downloaded_files),
                'zip_size_bytes': zip_size,
                'original_size_bytes': total_original_size,
                'collect_time_seconds': collect_time,
                'download_time_seconds': download_time,
                'zip_time_seconds': zip_time,
                'upload_time_seconds': upload_time,
                'total_time_seconds': total_time
            }
            
        except Exception as e:
            logger.error(f"Failed to create ZIP from S3: {e}", exc_info=True)
            raise


# Legacy function name for backwards compatibility
async def create_zip_from_s3(s3_prefix: str, zip_key: str) -> Dict[str, any]:
    """Legacy function - redirects to create_zip_from_storage"""
    return await create_zip_from_storage(s3_prefix, zip_key)

