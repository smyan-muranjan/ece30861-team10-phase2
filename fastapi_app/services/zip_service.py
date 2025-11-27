"""
ZIP Service - Optimized for Speed
Creates downloadable ZIP files from storage artifacts (S3 or local)
Uses ZIP_STORED (no compression) for maximum speed since ML models don't compress well.
"""

import io
import logging
import os
import time
import zipfile
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from typing import Any, Dict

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

    async def create_zip_from_storage(
        storage_prefix: str, zip_key: str
    ) -> Dict[str, Any]:
        """Create ZIP from local storage files (no compression for speed)"""
        try:
            start_time = time.time()
            logger.info(
                f"📦 Creating ZIP from local storage: {storage_prefix} -> {zip_key}"
            )

            source_path = os.path.join(LOCAL_STORAGE_DIR, storage_prefix)
            zip_path = os.path.join(LOCAL_STORAGE_DIR, zip_key)

            # Skip if ZIP already exists (caching)
            if os.path.exists(zip_path):
                zip_size = os.path.getsize(zip_path)
                logger.info(
                    f"✅ ZIP already exists (cache hit): {zip_path} "
                    f"({zip_size / 1024 / 1024:.1f} MB)"
                )

                # Count files for metadata
                file_count = 0
                total_original_size = 0
                for root, _, files in os.walk(source_path):
                    file_count += len(files)
                    for file in files:
                        total_original_size += os.path.getsize(os.path.join(root, file))

                return {
                    "zip_key": zip_key,
                    "file_count": file_count,
                    "zip_size_bytes": zip_size,
                    "original_size_bytes": total_original_size,
                    "zip_path": zip_path,
                    "compression_time_seconds": 0.0,
                    "cached": True,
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
            logger.info(
                f"Found {file_count} files ({total_original_size / 1024 / 1024:.1f} MB)"
            )

            # Create ZIP with no compression (STORED mode)
            with zipfile.ZipFile(zip_path, "w", COMPRESSION_METHOD) as zip_file:
                for file_path, arcname, _ in files_to_zip:
                    zip_file.write(file_path, arcname)

            zip_size = os.path.getsize(zip_path)
            elapsed_time = time.time() - start_time

            logger.info(
                f"✅ ZIP created in {elapsed_time:.2f}s: "
                f"{file_count} files, "
                f"original={total_original_size / 1024 / 1024:.1f} MB, "
                f"zipped={zip_size / 1024 / 1024:.1f} MB "
                f"(no compression)"
            )

            return {
                "zip_key": zip_key,
                "file_count": file_count,
                "zip_size_bytes": zip_size,
                "original_size_bytes": total_original_size,
                "zip_path": zip_path,
                "compression_time_seconds": elapsed_time,
            }

        except Exception as e:
            logger.error(f"Failed to create ZIP from local storage: {e}", exc_info=True)
            raise

else:

    import boto3
    import tarfile
    import threading

    S3_BUCKET = os.environ.get("AWS_BUCKET", "ece461-p2-registry")
    S3_REGION = os.environ.get("AWS_REGION", "us-east-1")

    def get_s3_client():
        """Get boto3 S3 client"""
        return boto3.client("s3", region_name=S3_REGION)

    class S3MultipartUploadWriter(io.RawIOBase):
        """
        A write-only file-like object that buffers incoming bytes
        and flushes them as multipart upload parts to S3.
        """

        def __init__(self, s3_client, bucket: str, key: str, min_part_size: int = 8 * 1024 * 1024):
            self.s3 = s3_client
            self.bucket = bucket
            self.key = key
            self.min_part_size = min_part_size
            
            self.upload_id = None
            self.parts = []
            self.part_number = 1
            self.buffer = io.BytesIO()
            self._is_closed = False
            self.total_bytes_uploaded = 0

            # Initialize multipart upload
            try:
                response = self.s3.create_multipart_upload(Bucket=self.bucket, Key=self.key)
                self.upload_id = response['UploadId']
                logger.info(f"Initiated multipart upload for {key} (UploadId: {self.upload_id})")
            except Exception as e:
                logger.error(f"Failed to initiate multipart upload: {e}")
                raise

        @property
        def closed(self):
            return self._is_closed

        def write(self, b):
            if self._is_closed:
                raise ValueError("I/O operation on closed file")
            
            self.buffer.write(b)
            
            # If buffer exceeds min_part_size, upload a part
            if self.buffer.tell() >= self.min_part_size:
                self._flush_part()
            
            return len(b)

        def _flush_part(self, last_part: bool = False):
            size = self.buffer.tell()
            if size == 0 and not last_part:
                return

            self.buffer.seek(0)
            data = self.buffer.read()
            
            # If it's not the last part and data is too small (shouldn't happen due to check above, but for safety)
            if not last_part and size < 5 * 1024 * 1024: # S3 minimum 5MB
                return

            try:
                # Upload part
                response = self.s3.upload_part(
                    Bucket=self.bucket,
                    Key=self.key,
                    PartNumber=self.part_number,
                    UploadId=self.upload_id,
                    Body=data
                )
                
                self.parts.append({
                    'PartNumber': self.part_number,
                    'ETag': response['ETag']
                })
                
                self.total_bytes_uploaded += size
                logger.debug(f"Uploaded part {self.part_number} ({size / 1024 / 1024:.2f} MB)")
                
                self.part_number += 1
                self.buffer = io.BytesIO() # Reset buffer
                
            except Exception as e:
                logger.error(f"Failed to upload part {self.part_number}: {e}")
                self._abort()
                raise

        def close(self):
            if self._is_closed:
                return

            try:
                # Flush remaining data as the last part
                self._flush_part(last_part=True)
                
                # Complete multipart upload
                if self.parts:
                    self.s3.complete_multipart_upload(
                        Bucket=self.bucket,
                        Key=self.key,
                        UploadId=self.upload_id,
                        MultipartUpload={'Parts': self.parts}
                    )
                    logger.info(f"Completed multipart upload for {self.key} ({self.total_bytes_uploaded / 1024 / 1024:.2f} MB)")
                else:
                    # Handle empty file case if necessary, though TAR usually has headers
                    logger.warning("No parts uploaded. Aborting multipart upload.")
                    self._abort()

            except Exception as e:
                logger.error(f"Failed to complete multipart upload: {e}")
                self._abort()
                raise
            finally:
                self._is_closed = True

        def _abort(self):
            if self.upload_id:
                try:
                    self.s3.abort_multipart_upload(
                        Bucket=self.bucket,
                        Key=self.key,
                        UploadId=self.upload_id
                    )
                    logger.warning(f"Aborted multipart upload {self.upload_id}")
                except Exception:
                    pass

        def tell(self):
            return self.total_bytes_uploaded + self.buffer.tell()

        def seekable(self):
            return False

        def readable(self):
            return False

        def writable(self):
            return True


    async def create_tar_stream_from_s3(
        storage_prefix: str, tar_key: str
    ) -> Dict[str, Any]:
        """
        Create TAR from S3 files using streaming to avoid memory issues.
        Streams S3 objects -> TAR stream -> S3 Multipart Upload.
        """
        start_time = time.time()
        s3_client = get_s3_client()
        
        logger.info(f"☁️  Creating Streaming TAR from s3://{S3_BUCKET}/{storage_prefix} -> {tar_key}")

        try:
            # Step 1: Collect all file keys
            collect_start = time.time()
            paginator = s3_client.get_paginator("list_objects_v2")
            file_objects = []

            for page in paginator.paginate(Bucket=S3_BUCKET, Prefix=storage_prefix):
                if "Contents" not in page:
                    continue

                for obj in page["Contents"]:
                    s3_key = obj["Key"]
                    file_size = obj["Size"]

                    # Skip directory markers and empty files if desired, 
                    # but TAR can handle empty files. Skipping directory markers is good.
                    if s3_key == storage_prefix or s3_key.endswith("/"):
                        continue

                    file_objects.append((s3_key, file_size))

            collect_time = time.time() - collect_start
            logger.info(f"Collected {len(file_objects)} files in {collect_time:.2f}s")

            if not file_objects:
                raise ValueError(f"No files found in s3://{S3_BUCKET}/{storage_prefix}")

            # Step 2: Stream to S3
            stream_start = time.time()
            total_original_size = 0
            
            # Create the multipart writer
            writer = S3MultipartUploadWriter(s3_client, S3_BUCKET, tar_key)
            
            try:
                # Open tarfile in stream mode writing to our custom writer
                # mode='w|' is for stream writing (no seeking)
                with tarfile.open(fileobj=writer, mode="w|") as tar:
                    for s3_key, file_size in file_objects:
                        # Calculate relative path for TAR
                        relative_path = s3_key[len(storage_prefix):].lstrip("/")
                        
                        # Create TarInfo
                        tar_info = tarfile.TarInfo(name=relative_path)
                        tar_info.size = file_size
                        tar_info.mtime = time.time() # Or use obj['LastModified'] if we had it
                        
                        # Get streaming body from S3
                        s3_obj = s3_client.get_object(Bucket=S3_BUCKET, Key=s3_key)
                        s3_stream = s3_obj['Body']
                        
                        # Add to TAR
                        # tarfile.addfile reads from fileobj until tar_info.size is reached
                        tar.addfile(tar_info, fileobj=s3_stream)
                        
                        total_original_size += file_size
                        # logger.debug(f"Added {relative_path} ({file_size} bytes)")

            except Exception as e:
                logger.error(f"Streaming failed: {e}")
                writer._abort() # Ensure we abort if tar writing fails
                raise
            finally:
                # Close writer to finish upload
                writer.close()

            stream_time = time.time() - stream_start
            total_time = time.time() - start_time
            
            final_size = writer.total_bytes_uploaded

            logger.info(
                f"✅ TAR streamed to s3://{S3_BUCKET}/{tar_key} in {stream_time:.2f}s "
                f"(total: {total_time:.2f}s). "
                f"Original: {total_original_size / 1024 / 1024:.1f} MB, "
                f"TAR: {final_size / 1024 / 1024:.1f} MB"
            )

            return {
                "zip_key": tar_key, # Keeping key name for compatibility
                "file_count": len(file_objects),
                "zip_size_bytes": final_size,
                "original_size_bytes": total_original_size,
                "collect_time_seconds": collect_time,
                "download_time_seconds": 0, # N/A
                "zip_time_seconds": stream_time, # It's all one stream now
                "upload_time_seconds": stream_time, # It's all one stream now
                "total_time_seconds": total_time,
            }

        except Exception as e:
            logger.error(f"Failed to create TAR from S3: {e}", exc_info=True)
            raise

    async def create_zip_from_storage(
        storage_prefix: str, zip_key: str
    ) -> Dict[str, Any]:
        """
        Create archive from S3 files. 
        NOW USES STREAMING TAR instead of ZIP for S3 to handle large files.
        """
        # Ensure extension is .tar if we can, but we must respect the input key.
        # If the user asks for .zip, we will still produce a TAR stream but write it to that key.
        # This might confuse some unarchivers, but it's the requested behavior to "Replace the entire ZIP-creation pipeline"
        # and "Does NOT compress... just pure streaming .tar".
        
        return await create_tar_stream_from_s3(storage_prefix, zip_key)


# Legacy function name for backwards compatibility
async def create_zip_from_s3(s3_prefix: str, zip_key: str) -> Dict[str, Any]:
    """Legacy function - redirects to create_zip_from_storage"""
    return await create_zip_from_storage(s3_prefix, zip_key)
