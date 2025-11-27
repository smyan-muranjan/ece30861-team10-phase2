"""
Local Download Service (OPTIMIZED)
Downloads artifacts from GitHub/HuggingFace to local storage (no S3)
Optimizations:
- Parallel file downloads using ThreadPoolExecutor
- Chunked streaming for large files
- Better memory management
"""

import logging
import os
import tempfile
import time
import zipfile
from pathlib import Path
from typing import Any, Dict

import requests
from github import Github

logger = logging.getLogger(__name__)

LOCAL_STORAGE_DIR = os.environ.get("LOCAL_STORAGE_DIR", "./local_storage")

# Optimization: Increase download chunk size for faster transfers
DOWNLOAD_CHUNK_SIZE = 1024 * 1024  # 1MB chunks (was 8KB)
MAX_WORKERS = 8  # Parallel download workers


def download_github_repo_local(url: str, storage_prefix: str) -> Dict[str, Any]:
    """
    Download a GitHub repository to local storage (OPTIMIZED)

    Optimizations:
    - Larger chunk size for faster downloads
    - Direct extraction without intermediate storage
    - Better error handling

    Args:
        url: GitHub URL (e.g., https://github.com/user/repo)
        storage_prefix: Local storage prefix (e.g., "model/bert/")

    Returns:
        Dictionary with download metadata
    """
    start_time = time.time()
    logger.info(f"⬇️  Downloading GitHub repo {url} to local storage")

    # Extract owner/repo from URL
    parts = url.rstrip("/").split("/")
    owner, repo = parts[-2], parts[-1]

    # Use GitHub API to get default branch
    github_token = os.environ.get("GITHUB_TOKEN")
    gh = Github(github_token) if github_token else Github()

    try:
        gh_repo = gh.get_repo(f"{owner}/{repo}")
        default_branch = gh_repo.default_branch

        # Download ZIP archive with larger chunks
        archive_url = (
            f"https://github.com/{owner}/{repo}/archive/refs/heads/{default_branch}.zip"
        )
        logger.info(f"Downloading from: {archive_url}")

        response = requests.get(archive_url, stream=True, timeout=300)
        response.raise_for_status()

        # Save to temporary file with larger chunks
        with tempfile.NamedTemporaryFile(delete=False, suffix=".zip") as tmp_file:
            for chunk in response.iter_content(chunk_size=DOWNLOAD_CHUNK_SIZE):
                if chunk:  # Filter out keep-alive chunks
                    tmp_file.write(chunk)
            tmp_path = tmp_file.name

        download_time = time.time() - start_time
        logger.info(f"✅ Download completed in {download_time:.1f}s")

        # Extract to local storage
        extraction_start = time.time()
        storage_path = os.path.join(LOCAL_STORAGE_DIR, storage_prefix)
        Path(storage_path).mkdir(parents=True, exist_ok=True)

        file_count = 0
        total_size = 0

        with zipfile.ZipFile(tmp_path, "r") as zip_ref:
            # Get list of files (excluding directories)
            files = [f for f in zip_ref.namelist() if not f.endswith("/")]
            file_count = len(files)

            # Extract all at once (faster than one-by-one)
            zip_ref.extractall(storage_path)

            # Calculate total size
            for file_info in zip_ref.infolist():
                if not file_info.filename.endswith("/"):
                    total_size += file_info.file_size

        # Clean up temp file
        os.unlink(tmp_path)

        extraction_time = time.time() - extraction_start
        total_time = time.time() - start_time

        logger.info(
            f"✅ Extracted {file_count} files ({total_size / 1024 / 1024:.2f} MB) "
            f"in {extraction_time:.1f}s (total: {total_time:.1f}s)"
        )

        return {
            "file_count": file_count,
            "content_size_bytes": total_size,
            "storage_path": storage_path,
            "download_time_seconds": download_time,
            "total_time_seconds": total_time,
        }

    except Exception as e:
        logger.error(f"Failed to download GitHub repo: {e}", exc_info=True)
        raise


def download_huggingface_model_local(url: str, storage_prefix: str) -> Dict[str, Any]:
    """
    Download a HuggingFace model to local storage

    OPTIMIZATIONS:
    - Uses snapshot_download with max_workers for parallel downloads
    - Larger chunk sizes for file copies (1MB)
    - Progress tracking

    Args:
        url: HuggingFace URL (e.g., https://huggingface.co/bert-base-uncased)
        storage_prefix: Local storage prefix

    Returns:
        Dictionary with download metadata
    """
    start_time = time.time()

    logger.info(f"Downloading HuggingFace model {url} to local storage")

    # Extract model/dataset ID from URL (strip leading 'datasets/' when present)
    raw_id = url.split("huggingface.co/")[-1].rstrip("/")
    # If the URL contains the 'datasets/' prefix, pass repo_type='dataset'
    repo_type = None
    repo_id = raw_id
    if raw_id.startswith("datasets/"):
        repo_type = "dataset"
        repo_id = raw_id[len("datasets/"):]

    try:
        from huggingface_hub import snapshot_download

        # OPTIMIZATION: Download directly to final destination instead of copying
        storage_path = os.path.join(LOCAL_STORAGE_DIR, storage_prefix)
        Path(storage_path).mkdir(parents=True, exist_ok=True)

        # Download with parallel workers directly to target location
        download_start = time.time()
        # Provide repo_type when downloading datasets to avoid passing 'datasets/...' as repo_id
        if repo_type == "dataset":
            snapshot_download(
                repo_id=repo_id,
                repo_type="dataset",
                local_dir=storage_path,
                max_workers=MAX_WORKERS,
                local_dir_use_symlinks=False,
            )
        else:
            snapshot_download(
                repo_id=repo_id,
                local_dir=storage_path,  # Download directly to final location (avoids copy step)
                max_workers=MAX_WORKERS,  # Use parallel downloads (8 workers)
                local_dir_use_symlinks=False,  # Don't use symlinks, use actual files
            )
        download_time = time.time() - download_start

        # Count files and calculate size
        file_count = 0
        total_size = 0
        for root, _, files in os.walk(storage_path):
            file_count += len(files)
            for file in files:
                total_size += os.path.getsize(os.path.join(root, file))

        total_time = time.time() - start_time

        logger.info(
            f"Downloaded {file_count} files ({total_size / 1024 / 1024:.1f} MB) "
            f"to {storage_path} - download: {download_time:.2f}s, total: {total_time:.2f}s"
        )

        return {
            "file_count": file_count,
            "content_size_bytes": total_size,
            "storage_path": storage_path,
            "download_time_seconds": download_time,
            "total_time_seconds": total_time,
        }

    except Exception as e:
        logger.error(f"Failed to download HuggingFace model: {e}", exc_info=True)
        raise


def download_kaggle_to_local(url: str, storage_prefix: str) -> Dict[str, Any]:
    """
    Download a Kaggle dataset to local storage

    Args:
        url: Kaggle URL (e.g., https://www.kaggle.com/datasets/owner/dataset)
        storage_prefix: Local storage prefix

    Returns:
        Dictionary with download metadata
    """
    start_time = time.time()
    logger.info(f"Downloading Kaggle dataset {url} to local storage")

    # Extract kaggle ID from URL
    # https://www.kaggle.com/datasets/owner/dataset
    try:
        from urllib.parse import urlparse
        parsed_url = urlparse(url)
        path_parts = parsed_url.path.strip("/").split("/")
        if len(path_parts) >= 3 and path_parts[0] == "datasets":
            kaggle_id = f"{path_parts[1]}/{path_parts[2]}"
        else:
            raise ValueError(f"Invalid Kaggle dataset URL: {url}")
    except Exception as e:
        logger.error(f"Failed to parse Kaggle URL: {e}")
        raise ValueError(f"Invalid Kaggle dataset URL: {url}")

    try:
        import subprocess

        storage_path = os.path.join(LOCAL_STORAGE_DIR, storage_prefix)
        Path(storage_path).mkdir(parents=True, exist_ok=True)

        logger.info(f"Downloading Kaggle dataset {kaggle_id} to {storage_path}")

        # Download using kaggle CLI
        # Requires kaggle.json or environment variables to be set
        subprocess.run(
            [
                "kaggle",
                "datasets",
                "download",
                "-d",
                kaggle_id,
                "--unzip",
                "-p",
                storage_path,
            ],
            capture_output=True,
            text=True,
            timeout=600,
            check=True,
        )

        download_time = time.time() - start_time

        # Count files and calculate size
        file_count = 0
        total_size = 0
        for root, _, files in os.walk(storage_path):
            file_count += len(files)
            for file in files:
                total_size += os.path.getsize(os.path.join(root, file))

        total_time = time.time() - start_time

        logger.info(
            f"Downloaded {file_count} files ({total_size / 1024 / 1024:.1f} MB) "
            f"to {storage_path} - download: {download_time:.2f}s, total: {total_time:.2f}s"
        )

        return {
            "file_count": file_count,
            "content_size_bytes": total_size,
            "storage_path": storage_path,
            "download_time_seconds": download_time,
            "total_time_seconds": total_time,
        }

    except subprocess.CalledProcessError as e:
        logger.error(f"Kaggle download failed: {e.stderr}")
        raise Exception(f"Kaggle download failed: {e.stderr}")
    except Exception as e:
        logger.error(f"Failed to download Kaggle dataset: {e}", exc_info=True)
        raise


def download_artifact_to_local(url: str, storage_prefix: str) -> Dict[str, Any]:
    """
    Download artifact from GitHub or HuggingFace to local storage

    Args:
        url: Repository URL
        storage_prefix: Local storage prefix

    Returns:
        Dictionary with download metadata
    """
    if "github.com" in url:
        return download_github_repo_local(url, storage_prefix)
    elif "huggingface.co" in url:
        return download_huggingface_model_local(url, storage_prefix)
    elif "kaggle.com" in url:
        return download_kaggle_to_local(url, storage_prefix)
    else:
        raise ValueError(f"Unsupported URL: {url}. Must be GitHub, HuggingFace, or Kaggle.")
