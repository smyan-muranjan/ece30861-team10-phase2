import logging
import os
import shutil
import subprocess
import sys
import tempfile
from concurrent.futures import ThreadPoolExecutor, as_completed
from typing import Any, Dict, Optional
from urllib.parse import urlparse

import boto3
import requests

logger = logging.getLogger()


class S3StreamUploader:
    """Handles streaming uploads directly to S3 with minimal memory usage."""

    def __init__(self, bucket_name: str):
        self.s3_client = boto3.client("s3")
        self.bucket_name = bucket_name
        self.chunk_size = 8 * 1024 * 1024  # 8MB chunks for multipart upload

    def stream_file_to_s3(
        self, file_stream, s3_key: str, file_size: Optional[int] = None
    ) -> Dict[str, Any]:
        """
        Stream a file directly to S3 using multipart upload if large.

        Args:
            file_stream: File-like object to read from
            s3_key: S3 key where to upload
            file_size: Optional file size for optimization

        Returns:
            Dict with upload metadata
        """
        # For small files (< 5MB), use simple upload
        if file_size and file_size < 5 * 1024 * 1024:
            self.s3_client.upload_fileobj(
                file_stream, self.bucket_name, s3_key)
            return {"s3_key": s3_key, "upload_type": "simple"}

        # For larger files, use multipart upload
        multipart_upload = self.s3_client.create_multipart_upload(
            Bucket=self.bucket_name, Key=s3_key
        )
        upload_id = multipart_upload["UploadId"]

        parts = []
        part_number = 1

        try:
            while True:
                chunk = file_stream.read(self.chunk_size)
                if not chunk:
                    break

                response = self.s3_client.upload_part(
                    Bucket=self.bucket_name,
                    Key=s3_key,
                    PartNumber=part_number,
                    UploadId=upload_id,
                    Body=chunk,
                )

                parts.append({"PartNumber": part_number,
                             "ETag": response["ETag"]})

                part_number += 1
                logger.info(f"Uploaded part {part_number - 1} to {s3_key}")

            # Complete the multipart upload
            self.s3_client.complete_multipart_upload(
                Bucket=self.bucket_name,
                Key=s3_key,
                UploadId=upload_id,
                MultipartUpload={"Parts": parts},
            )

            return {"s3_key": s3_key, "upload_type": "multipart", "parts": len(parts)}

        except Exception as e:
            # Abort the multipart upload on error
            self.s3_client.abort_multipart_upload(
                Bucket=self.bucket_name, Key=s3_key, UploadId=upload_id
            )
            logger.error(f"Failed to upload {s3_key}: {e}")
            raise

    def stream_url_to_s3(self, url: str, s3_key: str) -> Dict[str, Any]:
        """
        Stream a URL directly to S3 without downloading to disk.

        Args:
            url: URL to download from
            s3_key: S3 key where to upload

        Returns:
            Dict with upload metadata
        """
        response = requests.get(url, stream=True, timeout=60)
        response.raise_for_status()

        content_length = int(response.headers.get("content-length", 0))

        return self.stream_file_to_s3(response.raw, s3_key, content_length)


def download_huggingface_to_s3_streaming(
    repo_id: str, s3_bucket: str, s3_prefix: str, repo_type: str = "model"
) -> Dict[str, Any]:
    """
    Download HuggingFace repo files directly to S3 with minimal memory usage.

    OPTIMIZATIONS:
    - Parallel downloads (MAX_WORKERS=8)
    - Streams directly to S3 without local storage
    - Progress tracking for large downloads

    Args:
        repo_id: HuggingFace repository ID (e.g., 'google-bert/bert-base-uncased')
        s3_bucket: S3 bucket name
        s3_prefix: S3 prefix for uploaded files

    Returns:
        Dict with download metadata
    """
    try:
        from huggingface_hub import hf_hub_url, list_repo_files
    except ImportError:
        raise Exception(
            "huggingface_hub is required for HuggingFace downloads.")

    import time

    MAX_WORKERS = 8  # Parallel downloads

    start_time = time.time()
    uploader = S3StreamUploader(s3_bucket)

    try:
        # Step 1: List all files (use repo_type to handle datasets vs models)
        list_start = time.time()
        files = list_repo_files(repo_id=repo_id, repo_type=repo_type)
        list_time = time.time() - list_start
        logger.info(
            f"Found {len(files)} files in {repo_id} ({list_time:.2f}s)")

        # Step 2: Download files in parallel
        def download_file(file_path: str) -> tuple[str, int]:
            """Download a single file - used for parallel execution"""
            try:
                # Use repo_type when constructing file URLs so dataset files
                # are fetched from the datasets endpoints instead of models.
                file_url = hf_hub_url(
                    repo_id=repo_id, filename=file_path, repo_type=repo_type
                )
                s3_key = f"{s3_prefix}/{file_path}"

                # Stream directly to S3
                uploader.stream_url_to_s3(file_url, s3_key)

                # Get file size from S3
                head = uploader.s3_client.head_object(
                    Bucket=s3_bucket, Key=s3_key)
                file_size = head["ContentLength"]

                logger.info(
                    f"Streamed {file_path} ({file_size / 1024 / 1024:.2f} MB) to S3"
                )
                return (s3_key, file_size)
            except Exception as err:
                logger.warning(f"Failed to stream file {file_path}: {err}")
                return (None, 0)  # type: ignore[return-value]

        download_start = time.time()
        uploaded_keys = []
        total_size = 0

        with ThreadPoolExecutor(max_workers=MAX_WORKERS) as executor:
            # Submit all download tasks
            future_to_file = {
                executor.submit(download_file, file_path): file_path
                for file_path in files
            }

            # Collect results as they complete
            completed = 0
            for future in as_completed(future_to_file):
                file_path = future_to_file[future]
                try:
                    s3_key, file_size = future.result()
                    if s3_key:
                        uploaded_keys.append(s3_key)
                        total_size += file_size

                    completed += 1
                    if completed % 10 == 0 or completed == len(files):
                        logger.info(
                            f"Progress: {completed}/{len(files)} files downloaded"
                        )

                except Exception as e:
                    logger.error(f"Failed to download {file_path}: {e}")
                    continue

        download_time = time.time() - download_start
        total_time = time.time() - start_time

        logger.info(
            f"Downloaded {len(uploaded_keys)}/{len(files)} files in {download_time:.2f}s "
            f"({total_size / 1024 / 1024:.1f} MB total, {total_time:.2f}s overall)"
        )

        return {
            "uploaded_keys": uploaded_keys,
            "total_size_bytes": total_size,
            "file_count": len(uploaded_keys),
            "download_time_seconds": download_time,
            "total_time_seconds": total_time,
        }

    except Exception as e:
        logger.error(f"HuggingFace streaming download failed: {e}")
        raise Exception(f"Hugging Face download failed (streaming): {e}")


def download_github_to_s3_streaming(
    url: str, s3_bucket: str, s3_prefix: str
) -> Dict[str, Any]:
    """
    Download GitHub repo files directly to S3 with minimal memory usage.
    Uses sparse checkout and streams files one at a time.

    Args:
        url: GitHub repository URL
        s3_bucket: S3 bucket name
        s3_prefix: S3 prefix for uploaded files

    Returns:
        Dict with download metadata
    """
    uploader = S3StreamUploader(s3_bucket)
    uploaded_keys = []
    total_size = 0

    # Use a minimal temp directory
    with tempfile.TemporaryDirectory(dir="/tmp") as tmpdir:
        try:
            parsed_url = urlparse(url)
            path_parts = parsed_url.path.strip("/").split("/")
            owner, repo = path_parts[0], path_parts[1]
            if repo.endswith(".git"):
                repo = repo[:-4]
            repo_git_url = f"https://github.com/{owner}/{repo}.git"
            repo_path = os.path.join(tmpdir, repo)

            # Clone with minimal depth
            logger.info(f"Cloning {repo_git_url}...")
            subprocess.run(
                [
                    "git",
                    "clone",
                    "--depth",
                    "1",
                    "--single-branch",
                    repo_git_url,
                    repo_path,
                ],
                capture_output=True,
                text=True,
                timeout=300,
                check=True,
            )

            # Remove .git directory to save space
            git_dir = os.path.join(repo_path, ".git")
            if os.path.exists(git_dir):
                shutil.rmtree(git_dir)

            # Stream each file to S3 immediately
            for root, dirs, files in os.walk(repo_path):
                for filename in files:
                    file_path = os.path.join(root, filename)
                    arcname = os.path.relpath(file_path, repo_path)
                    s3_key = f"{s3_prefix}/{arcname}"

                    try:
                        file_size = os.path.getsize(file_path)

                        with open(file_path, "rb") as f:
                            uploader.stream_file_to_s3(f, s3_key, file_size)

                        uploaded_keys.append(s3_key)
                        total_size += file_size

                        # Delete the file immediately after upload to save space
                        os.remove(file_path)
                        logger.info(
                            f"Streamed and removed {arcname} ({file_size} bytes)"
                        )

                    except Exception as err:
                        logger.warning(
                            f"Failed to stream file {arcname}: {err}")
                        continue

            return {
                "uploaded_keys": uploaded_keys,
                "total_size_bytes": total_size,
                "file_count": len(uploaded_keys),
            }

        except Exception as ex:
            raise Exception(f"GitHub streaming download failed: {ex}")


def download_kaggle_to_s3_streaming(
    kaggle_id: str, s3_bucket: str, s3_prefix: str
) -> Dict[str, Any]:
    """
    Download Kaggle dataset files directly to S3.
    Uses 'kaggle datasets download' and streams files.

    Args:
        kaggle_id: Kaggle dataset ID (e.g., 'owner/dataset')
        s3_bucket: S3 bucket name
        s3_prefix: S3 prefix for uploaded files

    Returns:
        Dict with download metadata
    """
    uploader = S3StreamUploader(s3_bucket)
    uploaded_keys = []
    total_size = 0

    # Use a minimal temp directory
    with tempfile.TemporaryDirectory(dir="/tmp") as tmpdir:
        try:
            logger.info(f"Downloading Kaggle dataset {kaggle_id}...")

            # Download using kaggle CLI
            # Requires kaggle.json or environment variables to be set

            # Find kaggle executable in the same directory as python
            kaggle_exe = "kaggle"
            python_dir = os.path.dirname(sys.executable)
            potential_kaggle = os.path.join(python_dir, "kaggle")
            if os.path.exists(potential_kaggle):
                kaggle_exe = potential_kaggle

            with subprocess.Popen(
                [
                    kaggle_exe,
                    "datasets",
                    "download",
                    "-d",
                    kaggle_id,
                    "--unzip",
                    "-p",
                    tmpdir,
                ],
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                bufsize=1,
                universal_newlines=True,
            ) as process:
                # `process.stdout` is typed as `Optional[IO[str]]` by subprocess.
                # Guard against `None` to satisfy static type checkers.
                if process.stdout is not None:
                    for line in process.stdout:
                        logger.info(f"[Kaggle] {line.strip()}")
                else:
                    logger.warning("Kaggle subprocess started with no stdout to read")

                if process.wait() != 0:
                    raise Exception(f"Kaggle download failed with return code {process.returncode}")

            # Stream each file to S3 immediately
            for root, dirs, files in os.walk(tmpdir):
                for filename in files:
                    file_path = os.path.join(root, filename)
                    arcname = os.path.relpath(file_path, tmpdir)
                    s3_key = f"{s3_prefix}/{arcname}"

                    try:
                        file_size = os.path.getsize(file_path)

                        with open(file_path, "rb") as f:
                            uploader.stream_file_to_s3(f, s3_key, file_size)

                        uploaded_keys.append(s3_key)
                        total_size += file_size

                        # Delete the file immediately after upload to save space
                        os.remove(file_path)
                        logger.info(
                            f"Streamed and removed {arcname} ({file_size} bytes)"
                        )

                    except Exception as err:
                        logger.warning(
                            f"Failed to stream file {arcname}: {err}")
                        continue

            return {
                "uploaded_keys": uploaded_keys,
                "total_size_bytes": total_size,
                "file_count": len(uploaded_keys),
            }

        except Exception as ex:
            logger.error(f"Kaggle streaming download failed: {ex}")
            raise Exception(f"Kaggle streaming download failed: {ex}")
