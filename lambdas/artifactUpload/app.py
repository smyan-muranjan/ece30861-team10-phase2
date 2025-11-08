"""
Artifact Upload Lambda Handler
Handles uploading MODEL, CODE, and DATASET artifacts.
"""

import json
import logging
import os
import sys
import tempfile
import time
import traceback
import zipfile
from pathlib import Path
from typing import Any, Dict, Optional
from urllib.parse import urlparse

import boto3
import requests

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


def download_and_zip(url: str, s3_bucket: str, s3_key: str) -> Dict[str, Any]:
    """
    Download artifact from URL, create zip file, and upload to S3.
    Returns metadata about the download.
    """
    logger.info("Starting download_and_zip for URL: %s", url)
    
    try:
        # Create temporary directory for downloads
        with tempfile.TemporaryDirectory() as tmpdir:
            # Determine artifact name from URL
            parsed_url = urlparse(url)
            path_parts = parsed_url.path.strip('/').split('/')
            
            if 'huggingface.co' in parsed_url.netloc:
                # For HF models, use model name
                if len(path_parts) >= 2:
                    artifact_name = f"{path_parts[-2]}_{path_parts[-1]}"
                else:
                    artifact_name = path_parts[-1] if path_parts else "hf_model"
            elif 'github.com' in parsed_url.netloc:
                # For GitHub repos, use repo name
                artifact_name = path_parts[-1] if path_parts else "github_repo"
            else:
                # Generic artifact
                artifact_name = path_parts[-1] if path_parts else "artifact"
            
            artifact_name = artifact_name.replace('.git', '')
            
            # Download the artifact
            # For simplicity, we'll download as a single file or use placeholder
            # In production, you'd want to:
            # - For HF: Use huggingface_hub library to download model files
            # - For GitHub: Clone the repo or download archive
            # - For direct files: Download the file
            
            download_path = os.path.join(tmpdir, artifact_name)
            
            # Simple download (for direct file URLs)
            try:
                logger.info("Downloading artifact from %s", url)
                response = requests.get(url, stream=True, timeout=60)
                response.raise_for_status()
                
                # Save downloaded content
                with open(download_path, 'wb') as f:
                    for chunk in response.iter_content(chunk_size=8192):
                        if chunk:
                            f.write(chunk)
                
                file_size = os.path.getsize(download_path)
                logger.info("Downloaded %s bytes", file_size)
                
            except requests.RequestException as e:
                # If direct download fails, create a metadata-only zip
                logger.warning("Direct download failed: %s. Creating metadata zip.", e)
                metadata_content = json.dumps({
                    "original_url": url,
                    "artifact_name": artifact_name,
                    "download_attempted": True,
                    "note": "This is a metadata placeholder. Actual artifact download may require special handling."
                }, indent=2)
                
                with open(download_path, 'w') as f:
                    f.write(metadata_content)
            
            # Create zip file
            zip_path = os.path.join(tmpdir, f"{artifact_name}.zip")
            logger.info("Creating zip file at %s", zip_path)
            
            with zipfile.ZipFile(zip_path, 'w', zipfile.ZIP_DEFLATED) as zipf:
                zipf.write(download_path, arcname=os.path.basename(download_path))
            
            zip_size = os.path.getsize(zip_path)
            logger.info("Created zip file: %s bytes", zip_size)
            
            # Upload to S3
            logger.info("Uploading to S3: bucket=%s, key=%s", s3_bucket, s3_key)
            s3_client = boto3.client('s3')
            s3_client.upload_file(zip_path, s3_bucket, s3_key)
            
            logger.info("Successfully uploaded artifact to S3")
            
            return {
                "artifact_name": artifact_name,
                "zip_size_bytes": zip_size,
                "s3_bucket": s3_bucket,
                "s3_key": s3_key
            }
            
    except Exception as e:
        logger.error("Error in download_and_zip: %s", e, exc_info=True)
        raise


def lambda_handler(event: Dict[str, Any], context: Any) -> Dict[str, Any]:
    """
    Main Lambda handler for artifact upload.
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
        
        # Skip metrics for DATASET
        if artifact_type == "DATASET":
            logger.info("[%s] DATASET category - skipping metric evaluation", request_id)
            
            # Store metadata in DynamoDB
            db_conn = open_db()
            try:
                base_dict = {
                    "url": url,
                    "s3_bucket": S3_BUCKET_NAME,
                    "s3_key": s3_key,
                    "category": artifact_type,
                    "name": name,
                    "version": version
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
                        "message": "Dataset uploaded successfully",
                        "resource_id": rid,
                        "canonical_key": canonical_key,
                        "s3_key": s3_key,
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
        
        # For MODEL and CODE: Evaluate metrics
        logger.info("[%s] Artifact is a %s. Proceeding with evaluation.", request_id, artifact_type)
        
        # Temporarily insert to DB to get resource_id for metrics
        db_conn = open_db()
        try:
            base_dict = {
                "url": url,
                "s3_bucket": S3_BUCKET_NAME,
                "s3_key": s3_key,
                "category": artifact_type,
                "name": name,
                "version": version
            }
            
            rid = upsert_resource(
                db_conn,
                category=artifact_type,
                canonical_key=canonical_key,
                base=base_dict,
                files=getattr(ctx, 'files', [])
            )
            db_conn.commit()
            
            logger.info("[%s] Temporarily inserted artifact %s with ID %s for evaluation.",
                       request_id, canonical_key, rid)
        except Exception as e:
            logger.error("[%s] Database error during temp insert: %s", request_id, e, exc_info=True)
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
                "statusCode": 500,
                "body": json.dumps({"error": f"Metric evaluation failed: {str(e)}"})
            }
        
        # Check thresholds
        if not check_ingest_threshold(scores, ctx):
            logger.warning("[%s] Ingest rejected for %s due to low score.", request_id, canonical_key)
            # Delete from database
            from src.db import delete_resource
            delete_resource(rid)
            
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
