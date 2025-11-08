"""
Artifact Upload Lambda Handler
Handles uploading MODEL, CODE, and DATASET artifacts.
Enhanced to download all files from GitHub repos and Hugging Face models.
"""

import json
import logging
import os
import sys
import tempfile
import time
import traceback
import zipfile
import subprocess
from pathlib import Path
from typing import Any, Dict, Optional, List
from urllib.parse import urlparse

import boto3
import requests

# CRITICAL: Set Hugging Face cache directories to /tmp BEFORE any imports
# AWS Lambda has read-only filesystem except /tmp
os.environ["HF_HOME"] = "/tmp/huggingface"
os.environ["HF_HUB_CACHE"] = "/tmp/huggingface/hub"
os.environ["TRANSFORMERS_CACHE"] = "/tmp/huggingface/transformers"
os.environ["HF_DATASETS_CACHE"] = "/tmp/huggingface/datasets"

# Add src to path for imports
sys.path.insert(0, str(Path(__file__).parent.parent.parent))

from src.core import (
    build_context_for_url,
    check_ingest_threshold,
    evaluate_metrics,
)
from src.db import open_db, upsert_resource

# Configure logging
logger = logging.getLogger()
log_level = os.environ.get("LOG_LEVEL", "INFO").upper()
logger.setLevel(getattr(logging, log_level, logging.INFO))

# Environment variables
S3_BUCKET_NAME = os.environ.get("S3_BUCKET_NAME")
DYNAMODB_TABLE_NAME = os.environ.get("DYNAMODB_TABLE_NAME")


def download_github_repo(url: str, tmpdir: str) -> tuple[str, int]:
    """
    Clone a GitHub repository and return the path to the cloned directory.
    
    Args:
        url: GitHub repository URL
        tmpdir: Temporary directory to clone into
        
    Returns:
        Tuple of (repo_path, total_size_bytes)
    """
    logger.info("Cloning GitHub repository: %s", url)
    
    # Extract owner and repo from URL
    parsed_url = urlparse(url)
    path_parts = parsed_url.path.strip('/').split('/')
    
    # Handle various GitHub URL formats
    if len(path_parts) >= 2:
        owner, repo = path_parts[0], path_parts[1]
        repo = repo.replace('.git', '')
    else:
        raise ValueError(f"Invalid GitHub URL format: {url}")
    
    # Construct clone URL
    clone_url = f"https://github.com/{owner}/{repo}.git"
    repo_path = os.path.join(tmpdir, repo)
    
    try:
        # Clone repository (shallow clone to save space and time)
        result = subprocess.run(
            ['git', 'clone', '--depth', '1', clone_url, repo_path],
            capture_output=True,
            text=True,
            timeout=300,  # 5 minute timeout
            check=True
        )
        logger.info("Git clone output: %s", result.stdout)
        
        # Remove .git directory to reduce size
        git_dir = os.path.join(repo_path, '.git')
        if os.path.exists(git_dir):
            import shutil
            shutil.rmtree(git_dir)
            logger.info("Removed .git directory")
        
        # Calculate total size
        total_size = 0
        file_count = 0
        for dirpath, dirnames, filenames in os.walk(repo_path):
            for filename in filenames:
                filepath = os.path.join(dirpath, filename)
                total_size += os.path.getsize(filepath)
                file_count += 1
        
        logger.info("Cloned %d files, total size: %d bytes", file_count, total_size)
        return repo_path, total_size
        
    except subprocess.TimeoutExpired:
        logger.error("Git clone timed out after 300 seconds")
        raise Exception("Repository clone timed out")
    except subprocess.CalledProcessError as e:
        logger.error("Git clone failed: %s\nStderr: %s", e, e.stderr)
        raise Exception(f"Failed to clone repository: {e.stderr}")
    except Exception as e:
        logger.error("Error cloning repository: %s", e, exc_info=True)
        raise


def download_huggingface_files(url: str, tmpdir: str) -> tuple[str, int]:
    """
    Download all files from a Hugging Face model or dataset.
    
    Args:
        url: Hugging Face model/dataset URL
        tmpdir: Temporary directory to download into
        
    Returns:
        Tuple of (download_path, total_size_bytes)
    """
    logger.info("Downloading Hugging Face files from: %s", url)
    
    try:
        from huggingface_hub import snapshot_download, list_repo_files
    except ImportError:
        logger.warning("huggingface_hub not available, attempting API download")
        return download_huggingface_via_api(url, tmpdir)
    
    # Extract repo ID from URL
    parsed_url = urlparse(url)
    path_parts = parsed_url.path.strip('/').split('/')
    
    if len(path_parts) >= 2:
        repo_id = f"{path_parts[-2]}/{path_parts[-1]}"
    else:
        raise ValueError(f"Invalid Hugging Face URL format: {url}")
    
    # Determine repo type
    repo_type = "model"
    if "/datasets/" in url:
        repo_type = "dataset"
    
    try:
        # Download all files using snapshot_download
        # Use /tmp for download path since Lambda filesystem is read-only elsewhere
        download_path = os.path.join(tmpdir, repo_id.replace('/', '_'))
        
        logger.info("Downloading snapshot of %s: %s", repo_type, repo_id)
        snapshot_download(
            repo_id=repo_id,
            repo_type=repo_type,
            local_dir=download_path,
            local_dir_use_symlinks=False,
            resume_download=True,
            cache_dir="/tmp/huggingface/hub"  # Explicitly use /tmp for cache
        )
        
        # Calculate total size
        total_size = 0
        file_count = 0
        for dirpath, dirnames, filenames in os.walk(download_path):
            for filename in filenames:
                filepath = os.path.join(dirpath, filename)
                total_size += os.path.getsize(filepath)
                file_count += 1
        
        logger.info("Downloaded %d files, total size: %d bytes", file_count, total_size)
        return download_path, total_size
        
    except Exception as e:
        logger.error("Error downloading from Hugging Face: %s", e, exc_info=True)
        raise


def download_huggingface_via_api(url: str, tmpdir: str) -> tuple[str, int]:
    """
    Fallback method to download Hugging Face files using REST API.
    
    Args:
        url: Hugging Face model/dataset URL
        tmpdir: Temporary directory to download into
        
    Returns:
        Tuple of (download_path, total_size_bytes)
    """
    logger.info("Using API fallback for Hugging Face download")
    
    parsed_url = urlparse(url)
    path_parts = parsed_url.path.strip('/').split('/')
    
    if len(path_parts) >= 2:
        repo_id = f"{path_parts[-2]}/{path_parts[-1]}"
        artifact_name = repo_id.replace('/', '_')
    else:
        raise ValueError(f"Invalid Hugging Face URL format: {url}")
    
    download_path = os.path.join(tmpdir, artifact_name)
    os.makedirs(download_path, exist_ok=True)
    
    # Try to list files via API
    api_url = f"https://huggingface.co/api/models/{repo_id}"
    if "/datasets/" in url:
        api_url = f"https://huggingface.co/api/datasets/{repo_id}"
    
    try:
        response = requests.get(api_url, timeout=30)
        response.raise_for_status()
        model_info = response.json()
        
        # Get list of files
        siblings = model_info.get('siblings', [])
        
        total_size = 0
        for file_info in siblings[:50]:  # Limit to first 50 files to avoid Lambda timeouts
            filename = file_info.get('rfilename', '')
            if not filename:
                continue
            
            file_url = f"https://huggingface.co/{repo_id}/resolve/main/{filename}"
            file_path = os.path.join(download_path, filename)
            
            # Create subdirectories if needed
            os.makedirs(os.path.dirname(file_path), exist_ok=True)
            
            try:
                logger.info("Downloading file: %s", filename)
                file_response = requests.get(file_url, stream=True, timeout=60)
                file_response.raise_for_status()
                
                with open(file_path, 'wb') as f:
                    for chunk in file_response.iter_content(chunk_size=8192):
                        if chunk:
                            f.write(chunk)
                
                file_size = os.path.getsize(file_path)
                total_size += file_size
                logger.info("Downloaded %s (%d bytes)", filename, file_size)
                
            except Exception as e:
                logger.warning("Failed to download file %s: %s", filename, e)
                continue
        
        return download_path, total_size
        
    except Exception as e:
        logger.error("API fallback failed: %s", e, exc_info=True)
        # Create a metadata file as last resort
        metadata_file = os.path.join(download_path, "metadata.json")
        metadata = {
            "original_url": url,
            "repo_id": repo_id,
            "note": "Full download failed. This is a placeholder."
        }
        with open(metadata_file, 'w') as f:
            json.dump(metadata, f, indent=2)
        
        return download_path, os.path.getsize(metadata_file)


def create_zip_from_directory(source_dir: str, zip_path: str) -> int:
    """
    Create a zip file from all contents of a directory.
    
    Args:
        source_dir: Directory to zip
        zip_path: Path where zip file should be created
        
    Returns:
        Size of created zip file in bytes
    """
    logger.info("Creating zip file from directory: %s", source_dir)
    
    with zipfile.ZipFile(zip_path, 'w', zipfile.ZIP_DEFLATED) as zipf:
        for root, dirs, files in os.walk(source_dir):
            for file in files:
                file_path = os.path.join(root, file)
                arcname = os.path.relpath(file_path, source_dir)
                zipf.write(file_path, arcname=arcname)
                logger.debug("Added to zip: %s", arcname)
    
    zip_size = os.path.getsize(zip_path)
    logger.info("Created zip file: %d bytes", zip_size)
    return zip_size


def download_and_zip(url: str, s3_bucket: str, s3_key: str) -> Dict[str, Any]:
    """
    Download artifact from URL (entire repo/model), create zip file, and upload to S3.
    Returns metadata about the download.
    """
    logger.info("Starting download_and_zip for URL: %s", url)
    
    try:
        # Create temporary directory for downloads (in /tmp which is writable)
        with tempfile.TemporaryDirectory(dir="/tmp") as tmpdir:
            # Determine artifact name from URL
            parsed_url = urlparse(url)
            path_parts = parsed_url.path.strip('/').split('/')
            
            is_github = 'github.com' in parsed_url.netloc
            is_huggingface = 'huggingface.co' in parsed_url.netloc
            
            if is_github:
                # Clone entire GitHub repository
                try:
                    artifact_path, content_size = download_github_repo(url, tmpdir)
                    artifact_name = os.path.basename(artifact_path)
                except Exception as e:
                    logger.error("Failed to clone GitHub repo: %s", e)
                    raise Exception(f"GitHub repository clone failed: {str(e)}")
                    
            elif is_huggingface:
                # Download all Hugging Face files
                try:
                    artifact_path, content_size = download_huggingface_files(url, tmpdir)
                    artifact_name = os.path.basename(artifact_path)
                except Exception as e:
                    logger.error("Failed to download Hugging Face files: %s", e)
                    raise Exception(f"Hugging Face download failed: {str(e)}")
                    
            else:
                # Fallback: single file download (original behavior)
                logger.info("Non-GitHub/HF URL, attempting direct download")
                artifact_name = path_parts[-1] if path_parts else "artifact"
                artifact_name = artifact_name.replace('.git', '')
                artifact_path = os.path.join(tmpdir, artifact_name)
                
                try:
                    response = requests.get(url, stream=True, timeout=60)
                    response.raise_for_status()
                    
                    with open(artifact_path, 'wb') as f:
                        for chunk in response.iter_content(chunk_size=8192):
                            if chunk:
                                f.write(chunk)
                    
                    content_size = os.path.getsize(artifact_path)
                    logger.info("Downloaded single file: %d bytes", content_size)
                    
                except requests.RequestException as e:
                    logger.warning("Direct download failed: %s. Creating metadata.", e)
                    metadata_content = json.dumps({
                        "original_url": url,
                        "artifact_name": artifact_name,
                        "note": "Download failed. This is a placeholder."
                    }, indent=2)
                    
                    with open(artifact_path, 'w') as f:
                        f.write(metadata_content)
                    content_size = os.path.getsize(artifact_path)
            
            # Create zip file
            zip_path = os.path.join(tmpdir, f"{artifact_name}.zip")
            
            if os.path.isdir(artifact_path):
                # Zip entire directory
                zip_size = create_zip_from_directory(artifact_path, zip_path)
            else:
                # Zip single file
                with zipfile.ZipFile(zip_path, 'w', zipfile.ZIP_DEFLATED) as zipf:
                    zipf.write(artifact_path, arcname=os.path.basename(artifact_path))
                zip_size = os.path.getsize(zip_path)
            
            logger.info("Created zip file: %d bytes (original content: %d bytes)", 
                       zip_size, content_size)
            
            # Upload to S3
            logger.info("Uploading to S3: bucket=%s, key=%s", s3_bucket, s3_key)
            s3_client = boto3.client('s3')
            s3_client.upload_file(zip_path, s3_bucket, s3_key)
            
            logger.info("Successfully uploaded artifact to S3")
            
            return {
                "artifact_name": artifact_name,
                "content_size_bytes": content_size,
                "zip_size_bytes": zip_size,
                "s3_bucket": s3_bucket,
                "s3_key": s3_key,
                "is_github": is_github,
                "is_huggingface": is_huggingface
            }
            
    except Exception as e:
        logger.error("Error in download_and_zip: %s", e, exc_info=True)
        raise


def lambda_handler(event: Dict[str, Any], context: Any) -> Dict[str, Any]:
    """
    Main Lambda handler for artifact upload.
    Handles GitHub repositories, Hugging Face models, and Hugging Face datasets.
    Rating system is applied only to repositories (CODE) and models (MODEL), not datasets (DATASET).
    """
    request_id = context.aws_request_id if context else "local"
    start_time = time.time()
    
    logger.info("[%s] Starting artifact creation request. Event: %s", request_id, json.dumps(event))
    
    try:
        # Parse request
        path_params = event.get("pathParameters", {})
        artifact_type = path_params.get("artifact_type", "").upper()
        
        body = event.get("body", "{}")
        if isinstance(body, str):
            body = json.loads(body)
        
        url = body.get("url")
        if not url:
            return {
                "statusCode": 400,
                "body": json.dumps({"error": "Missing 'url' in request body"})
            }
        
        logger.info("[%s] Request details: Type=%s, URL=%s", request_id, artifact_type, url)
        
        # Build context for URL
        try:
            category, ctx = build_context_for_url(url)
            logger.info("[%s] Built context: category=%s", request_id, category)
        except Exception as e:
            logger.error("[%s] Failed to build context: %s", request_id, e, exc_info=True)
            return {
                "statusCode": 400,
                "body": json.dumps({"error": f"Invalid or unsupported URL: {str(e)}"})
            }
        
        # Determine artifact type from URL if path parameter doesn't match
        if artifact_type and artifact_type != category:
            logger.warning(
                "[%s] URL type mismatch: Path specified %s, but URL parsed as %s. Proceeding with parsed type %s.",
                request_id, artifact_type, category, category
            )
            artifact_type = category
        else:
            artifact_type = category
        
        # Build canonical key
        name = getattr(ctx, 'hf_id', None) or getattr(ctx, 'name', None) or url.split('/')[-1]
        version = 'hf' if getattr(ctx, 'hf_id', None) else 'git'
        canonical_key = f"{artifact_type.lower()}::{name}::{version}"
        
        logger.info("[%s] Determined name='%s', version='%s', canonical_key='%s'",
                   request_id, name, version, canonical_key)
        
        # Prepare S3 path
        s3_key = f"{artifact_type.lower()}/{name}/{version}/artifact_bundle.zip"
        
        logger.info("[%s] Preparing to store artifact content in s3://%s/%s",
                   request_id, S3_BUCKET_NAME, s3_key)
        
        # Download and zip the artifact
        try:
            download_metadata = download_and_zip(url, S3_BUCKET_NAME, s3_key)
            logger.info("[%s] Successfully uploaded artifact to s3://%s/%s",
                       request_id, S3_BUCKET_NAME, s3_key)
        except Exception as e:
            logger.error("[%s] Failed to download/zip artifact: %s", request_id, e, exc_info=True)
            return {
                "statusCode": 500,
                "body": json.dumps({"error": f"Failed to process artifact: {str(e)}"})
            }
        
        # Skip metrics for DATASET (only apply rating to CODE and MODEL)
        if artifact_type == "DATASET":
            logger.info("[%s] DATASET category - skipping metric evaluation and rating", request_id)
            
            db_conn = open_db()
            try:
                base_dict = {
                    "url": url,
                    "s3_bucket": S3_BUCKET_NAME,
                    "s3_key": s3_key,
                    "category": artifact_type,
                    "name": name,
                    "version": version,
                    "download_metadata": download_metadata
                }
                
                rid = upsert_resource(
                    db_conn,
                    category=artifact_type,
                    canonical_key=canonical_key,
                    base=base_dict,
                    files=[]
                )
                db_conn.commit()
                
                logger.info("[%s] Stored DATASET metadata with resource_id=%s", request_id, rid)
                
                elapsed = time.time() - start_time
                return {
                    "statusCode": 201,
                    "body": json.dumps({
                        "message": "Dataset uploaded successfully (no rating applied)",
                        "resource_id": rid,
                        "canonical_key": canonical_key,
                        "s3_key": s3_key,
                        "content_size_bytes": download_metadata.get("content_size_bytes"),
                        "zip_size_bytes": download_metadata.get("zip_size_bytes"),
                        "elapsed_time_seconds": round(elapsed, 2)
                    })
                }
            except Exception as e:
                logger.error("[%s] Database error for DATASET: %s", request_id, e, exc_info=True)
                db_conn.rollback()
                return {
                    "statusCode": 500,
                    "body": json.dumps({"error": "Database error saving dataset metadata."})
                }
            finally:
                db_conn.close()
        
        # For MODEL and CODE: Evaluate metrics and apply rating system
        logger.info("[%s] Artifact is a %s. Proceeding with evaluation and rating.", request_id, artifact_type)
        
        # Insert to DB to get resource_id for metrics
        db_conn = open_db()
        try:
            base_dict = {
                "url": url,
                "s3_bucket": S3_BUCKET_NAME,
                "s3_key": s3_key,
                "category": artifact_type,
                "name": name,
                "version": version,
                "download_metadata": download_metadata
            }
            
            rid = upsert_resource(
                db_conn,
                category=artifact_type,
                canonical_key=canonical_key,
                base=base_dict,
                files=getattr(ctx, 'files', [])
            )
            db_conn.commit()
            
            logger.info("[%s] Inserted artifact %s with ID %s for evaluation.",
                       request_id, canonical_key, rid)
        except Exception as e:
            logger.error("[%s] Database error during insert: %s", request_id, e, exc_info=True)
            db_conn.rollback()
            return {
                "statusCode": 500,
                "body": json.dumps({"error": "Database error during initial save."})
            }
        finally:
            db_conn.close()
        
        # Evaluate metrics
        try:
            scores, net_score, latencies = evaluate_metrics(rid, artifact_type, ctx)
            logger.info("[%s] Metrics evaluation complete: net_score=%.3f", request_id, net_score)
        except Exception as e:
            logger.error("[%s] Metric evaluation failed: %s", request_id, e, exc_info=True)
            return {
                "statusCode": 400,
                "body": json.dumps({"error": f"Metric evaluation failed: {str(e)}"})
            }
        
        # Check thresholds
        if not check_ingest_threshold(scores, ctx):
            logger.warning("[%s] Ingest rejected for %s due to low score.", request_id, canonical_key)
            from src.db import delete_resource
            try:
                delete_resource(rid)
            except Exception:
                pass
            
            return {
                "statusCode": 424,
                "body": json.dumps({"error": "Artifact is not registered due to disqualified rating."})
            }
        
        logger.info("[%s] Ingest approved for %s", request_id, canonical_key)
        
        elapsed = time.time() - start_time
        
        return {
            "statusCode": 201,
            "body": json.dumps({
                "message": "Artifact uploaded and evaluated successfully",
                "resource_id": rid,
                "canonical_key": canonical_key,
                "s3_key": s3_key,
                "content_size_bytes": download_metadata.get("content_size_bytes"),
                "zip_size_bytes": download_metadata.get("zip_size_bytes"),
                "net_score": round(net_score, 3),
                "metrics": {k: round(v, 3) for k, v in scores.items()},
                "elapsed_time_seconds": round(elapsed, 2)
            })
        }
        
    except Exception as e:
        logger.error("[%s] Unexpected error: %s\n%s", request_id, e, traceback.format_exc())
        return {
            "statusCode": 500,
            "body": json.dumps({"error": f"Internal server error: {str(e)}"})
        }
