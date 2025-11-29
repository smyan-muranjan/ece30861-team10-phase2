"""
Helper function for downloading artifacts to S3.
Shared between Upload Lambda and Upload Worker Lambda.
"""

import logging
from typing import Any, Dict
from urllib.parse import urlparse

from .s3_streaming import s3_client  # Reuse global client
from .s3_streaming import (
    S3StreamUploader,
    download_github_to_s3_streaming,
    download_huggingface_to_s3_streaming,
    download_kaggle_to_s3_streaming,
)

logger = logging.getLogger(__name__)


def download_to_s3_streaming(
    url: str, s3_bucket: str, s3_prefix: str
) -> Dict[str, Any]:
    """
    Stream files directly to S3 without zipping.
    Files are stored in their original structure under the s3_prefix.

    Args:
        url: Source URL (GitHub or HuggingFace)
        s3_bucket: Target S3 bucket
        s3_prefix: S3 prefix where files will be stored (e.g., "model/bert-base/hf")

    Returns:
        Dict with download metadata
    """
    logger.info("Starting streaming download for URL: %s", url)

    parsed_url = urlparse(url)
    is_github = "github.com" in parsed_url.netloc
    is_huggingface = "huggingface.co" in parsed_url.netloc
    is_kaggle = "kaggle.com" in parsed_url.netloc

    artifact_name = url.split("/")[-1].replace(".git", "")

    try:
        if is_huggingface:
            # Extract repo_id from URL robustly.
            path_parts = parsed_url.path.strip("/").split("/")
            repo_id = ""
            if path_parts and path_parts[0].lower() == "datasets":
                # datasets/<maybe_namespace>/<name>
                remaining = path_parts[1:]
                if len(remaining) >= 2:
                    repo_id = "/".join(remaining[:2])
                elif len(remaining) == 1:
                    repo_id = remaining[0]
                else:
                    repo_id = ""
            else:
                # For models or other HF repos, take the last two path segments
                tail = path_parts[-2:] if len(path_parts) >= 2 else path_parts
                repo_id = "/".join(tail)

            logger.info("Streaming HuggingFace repo %s directly to S3...", repo_id)

            repo_type = (
                "dataset"
                if path_parts and path_parts[0].lower() == "datasets"
                else "model"
            )

            result = download_huggingface_to_s3_streaming(
                repo_id=repo_id,
                s3_bucket=s3_bucket,
                s3_prefix=s3_prefix,
                repo_type=repo_type,
            )

            uploaded_keys = result["uploaded_keys"]
            content_size = result["total_size_bytes"]

        elif is_github:
            logger.info("Streaming GitHub repo directly to S3...")

            result = download_github_to_s3_streaming(
                url=url, s3_bucket=s3_bucket, s3_prefix=s3_prefix
            )

            uploaded_keys = result["uploaded_keys"]
            content_size = result["total_size_bytes"]

        elif is_kaggle:
            logger.info("Streaming Kaggle dataset directly to S3...")

            # Extract kaggle ID from URL
            path_parts = parsed_url.path.strip("/").split("/")
            if len(path_parts) >= 3 and path_parts[0] == "datasets":
                kaggle_id = f"{path_parts[1]}/{path_parts[2]}"
            else:
                raise ValueError(f"Invalid Kaggle dataset URL: {url}")

            result = download_kaggle_to_s3_streaming(
                kaggle_id=kaggle_id, s3_bucket=s3_bucket, s3_prefix=s3_prefix
            )

            uploaded_keys = result["uploaded_keys"]
            content_size = result["total_size_bytes"]

        else:
            # Direct URL download
            logger.info("Streaming direct URL to S3...")
            uploader = S3StreamUploader(s3_bucket)
            s3_key_full = f"{s3_prefix}/{artifact_name}"

            result = uploader.stream_url_to_s3(url, s3_key_full)
            uploaded_keys = [s3_key_full]
            content_size = result.get("size", 0)

        logger.info(
            f"Successfully streamed {len(uploaded_keys)} files to S3 ({content_size} bytes total)"
        )

        return {
            "artifact_name": artifact_name,
            "content_size_bytes": content_size,
            "s3_bucket": s3_bucket,
            "s3_prefix": s3_prefix,
            "is_github": is_github,
            "is_huggingface": is_huggingface,
            "is_kaggle": is_kaggle,
            "file_count": len(uploaded_keys),
            "uploaded_keys": uploaded_keys,
        }

    except Exception as e:
        logger.error(f"Streaming download failed: {e}", exc_info=True)
        raise Exception(f"Failed to stream files to S3: {str(e)}")


def check_s3_exists(bucket: str, prefix: str) -> bool:
    """Check if artifacts already exist in S3."""
    try:
        response = s3_client.list_objects_v2(Bucket=bucket, Prefix=prefix, MaxKeys=1)
        return "Contents" in response
    except Exception as e:
        logger.warning(f"Failed to check S3 existence: {e}")
        return False


def get_s3_stats(bucket: str, prefix: str) -> Dict[str, Any]:
    """Get stats for existing S3 artifacts."""
    try:
        paginator = s3_client.get_paginator("list_objects_v2")
        total_size = 0
        file_count = 0
        uploaded_keys = []

        for page in paginator.paginate(Bucket=bucket, Prefix=prefix):
            if "Contents" in page:
                for obj in page["Contents"]:
                    total_size += obj["Size"]
                    file_count += 1
                    uploaded_keys.append(obj["Key"])

        return {
            "content_size_bytes": total_size,
            "file_count": file_count,
            "uploaded_keys": uploaded_keys,
        }
    except Exception as e:
        logger.error(f"Failed to get S3 stats: {e}")
        return {
            "content_size_bytes": 0,
            "file_count": 0,
            "uploaded_keys": [],
        }
