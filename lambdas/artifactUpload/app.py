import json
import logging
import os
import sys
import time
import traceback
from pathlib import Path
from typing import Any, Dict
from urllib.parse import urlparse

import boto3

# Initialize Lambda client for invoking ZIP creation Lambda
lambda_client = boto3.client('lambda')

os.environ["HF_HOME"] = "/tmp/huggingface"
os.environ["HF_HUB_CACHE"] = "/tmp/huggingface/hub"
os.environ["TRANSFORMERS_CACHE"] = "/tmp/huggingface/transformers"
os.environ["HF_DATASETS_CACHE"] = "/tmp/huggingface/datasets"

sys.path.insert(0, str(Path(__file__).parent.parent.parent))
from src.core import build_context_for_url, check_ingest_threshold, evaluate_metrics
from src.db import open_db, upsert_resource, delete_resource
from lambdas.artifactUpload.s3_streaming import (
    download_huggingface_to_s3_streaming,
    download_github_to_s3_streaming,
    S3StreamUploader
)

logger = logging.getLogger()
logger.setLevel(getattr(logging, os.environ.get("LOG_LEVEL", "INFO").upper(), logging.INFO))
S3_BUCKET_NAME = os.environ.get("S3_BUCKET_NAME")


def download_to_s3_streaming(url: str, s3_bucket: str, s3_prefix: str) -> Dict[str, Any]:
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
    
    artifact_name = url.split("/")[-1].replace(".git", "")
    
    try:
        if is_huggingface:
            # Extract repo_id from URL
            repo_id = "/".join(urlparse(url).path.strip("/").split("/")[-2:])
            logger.info(f"Streaming HuggingFace repo {repo_id} directly to S3...")
            
            result = download_huggingface_to_s3_streaming(
                repo_id=repo_id,
                s3_bucket=s3_bucket,
                s3_prefix=s3_prefix
            )
            
            uploaded_keys = result["uploaded_keys"]
            content_size = result["total_size_bytes"]
            
        elif is_github:
            logger.info(f"Streaming GitHub repo directly to S3...")
            
            result = download_github_to_s3_streaming(
                url=url,
                s3_bucket=s3_bucket,
                s3_prefix=s3_prefix
            )
            
            uploaded_keys = result["uploaded_keys"]
            content_size = result["total_size_bytes"]
            
        else:
            # Direct URL download
            logger.info(f"Streaming direct URL to S3...")
            uploader = S3StreamUploader(s3_bucket)
            s3_key_full = f"{s3_prefix}/{artifact_name}"
            
            uploader.stream_url_to_s3(url, s3_key_full)
            uploaded_keys = [s3_key_full]
            
            # Get file size from S3
            s3_client = boto3.client('s3')
            head = s3_client.head_object(Bucket=s3_bucket, Key=s3_key_full)
            content_size = head['ContentLength']
        
        logger.info(f"Successfully streamed {len(uploaded_keys)} files to S3 ({content_size} bytes total)")
        
        return {
            "artifact_name": artifact_name,
            "content_size_bytes": content_size,
            "s3_bucket": s3_bucket,
            "s3_prefix": s3_prefix,
            "is_github": is_github,
            "is_huggingface": is_huggingface,
            "file_count": len(uploaded_keys),
            "uploaded_keys": uploaded_keys
        }
        
    except Exception as e:
        logger.error(f"Streaming download failed: {e}", exc_info=True)
        raise Exception(f"Failed to stream files to S3: {str(e)}")


def cleanup_s3_artifact(s3_bucket: str, s3_prefix: str, uploaded_keys: list) -> None:
    """Clean up S3 artifacts if rating fails."""
    try:
        s3_client = boto3.client('s3')
        for key in uploaded_keys:
            s3_client.delete_object(Bucket=s3_bucket, Key=key)
        logger.info("Cleaned up %d files from s3://%s/%s", len(uploaded_keys), s3_bucket, s3_prefix)
    except Exception as e:
        logger.warning("Failed to clean up S3 artifacts at %s: %s", s3_prefix, e)


def lambda_handler(event: Dict[str, Any], context: Any) -> Dict[str, Any]:
    request_id = context.aws_request_id if context else "local"
    start_time = time.time()
    logger.info(f"[{request_id}] Starting artifact creation request. Event: {json.dumps(event)}")
    
    try:
        path_params = event.get("pathParameters", {})
        artifact_type = (path_params.get("artifact_type", "") or "").upper()
        
        body = event.get("body", "{}")
        if isinstance(body, str):
            body = json.loads(body)
        
        url = body.get("url")
        if not url:
            return {
                "statusCode": 400,
                "body": json.dumps({"error": "Missing 'url' in request body"})
            }
        
        logger.info(f"[{request_id}] Request details: Type={artifact_type}, URL={url}")
        
        # Step 1: Build context
        try:
            category, ctx = build_context_for_url(url)
            logger.info(f"[{request_id}] Built context: category={category}")
        except Exception as e:
            logger.error(f"[{request_id}] Failed to build context: {e}", exc_info=True)
            return {
                "statusCode": 400,
                "body": json.dumps({"error": f"Invalid or unsupported URL: {str(e)}"})
            }
        
        # Validate artifact type
        if artifact_type and category and artifact_type.lower() != category.lower():
            logger.warning(f"[{request_id}] Artifact type mismatch: Got path {artifact_type}, url resolved {category}")
            return {
                "statusCode": 400,
                "body": json.dumps({"error": f"Artifact type mismatch: {artifact_type} vs {category}"})
            }
        
        # Determine artifact metadata
        name = getattr(ctx, 'hf_id', None) or getattr(ctx, 'name', None) or url.split('/')[-1]
        version = 'hf' if getattr(ctx, 'hf_id', None) else 'git'
        canonical_key = f"{category.lower()}::{name}::{version}"
        s3_prefix = f"{category.lower()}/{name}/{version}"
        
        # Step 2: Handle DATASET category (skip rating, upload directly)
        if category and category.upper() == "DATASET":
            logger.info(f"[{request_id}] DATASET category - skipping rating, proceeding with upload")
            
            # Upload to S3
            try:
                download_metadata = download_to_s3_streaming(url, S3_BUCKET_NAME, s3_prefix)
                logger.info(f"[{request_id}] Successfully uploaded dataset to s3://{S3_BUCKET_NAME}/{s3_prefix}")
            except Exception as e:
                logger.error(f"[{request_id}] Failed to download/zip dataset: {e}", exc_info=True)
                return {
                    "statusCode": 500,
                    "body": json.dumps({"error": f"Failed to process dataset: {str(e)}"})
                }
            
            # Store in database
            db_conn = open_db()
            try:
                # Extract and flatten download_metadata
                content_size_bytes = download_metadata.get("content_size_bytes", 0)
                file_count = download_metadata.get("file_count", 0)
                is_github = download_metadata.get("is_github", False)
                is_huggingface = download_metadata.get("is_huggingface", False)
                uploaded_keys = download_metadata.get("uploaded_keys", [])
                
                # Prepare ZIP tracking fields
                zip_key = f"downloads/artifact-{canonical_key.replace('::', '-')}.zip"
                
                base_dict = {
                    "url": url,
                    "s3_bucket": S3_BUCKET_NAME,
                    "s3_prefix": s3_prefix,
                    "category": category,
                    "name": name,
                    "version": version,
                    "content_size_bytes": content_size_bytes,
                    "file_count": file_count,
                    "is_github": is_github,
                    "is_huggingface": is_huggingface,
                    "uploaded_keys": uploaded_keys,  # Keep as array for S3 cleanup
                    "zip_key": zip_key,
                    "zip_status": "pending"  # ZIP will be created asynchronously
                }
                
                rid = upsert_resource(
                    db_conn,
                    category=category,
                    canonical_key=canonical_key,
                    base=base_dict,
                    files=[]
                )
                db_conn.commit()
                
                logger.info(f"[{request_id}] Stored DATASET metadata with resource_id={rid}")
                
                # Trigger ZIP creation Lambda asynchronously
                try:
                    zip_lambda_name = os.environ.get('ZIP_LAMBDA_NAME', f"{os.environ.get('AWS_STACK_NAME', 'ece461-pr-32')}-ArtifactZipFunction")
                    logger.info(f"[{request_id}] Triggering ZIP creation Lambda: {zip_lambda_name}")
                    
                    lambda_client.invoke(
                        FunctionName=zip_lambda_name,
                        InvocationType='Event',  # Asynchronous invocation
                        Payload=json.dumps({
                            'resource_id': rid,
                            's3_bucket': S3_BUCKET_NAME,
                            's3_prefix': s3_prefix,
                            'zip_key': zip_key
                        })
                    )
                    logger.info(f"[{request_id}] ZIP Lambda invoked successfully")
                except Exception as e:
                    logger.error(f"[{request_id}] Failed to invoke ZIP Lambda: {e}", exc_info=True)
                    # Don't fail the upload if ZIP creation trigger fails
                
                # Generate pre-signed URL for download (even though ZIP may not exist yet)
                s3_client = boto3.client('s3')
                download_url = s3_client.generate_presigned_url(
                    'get_object',
                    Params={'Bucket': S3_BUCKET_NAME, 'Key': zip_key},
                    ExpiresIn=3600  # 1 hour
                )
                
                elapsed = time.time() - start_time
                return {
                    "statusCode": 201,
                    "body": json.dumps({
                        "metadata": {
                            "name": name,
                            "id": str(rid),
                            "type": category.lower()
                        },
                        "data": {
                            "url": url,
                            "download_url": download_url
                        }
                    })
                }
            except Exception as e:
                logger.error(f"[{request_id}] Database error for DATASET: {e}", exc_info=True)
                db_conn.rollback()
                return {
                    "statusCode": 500,
                    "body": json.dumps({"error": "Database error saving dataset metadata."})
                }
            finally:
                db_conn.close()
        
        # Step 3: For MODEL/CODE, rate FIRST before uploading
        logger.info(f"[{request_id}] {category} artifact - rating before upload to save storage costs")
        
        # Create temporary database entry for rating (without S3 info)
        db_conn = open_db()
        rid = None
        try:
            base_dict = {
                "url": url,
                "category": category,
                "name": name,
                "version": version,
                "pending_upload": True  # Mark as pending upload
            }
            
            rid = upsert_resource(
                db_conn,
                category=category,
                canonical_key=canonical_key,
                base=base_dict,
                files=getattr(ctx, 'files', [])
            )
            db_conn.commit()
            logger.info(f"[{request_id}] Created temporary resource {rid} for rating")
        except Exception as e:
            logger.error(f"[{request_id}] Database error during temporary insert: {e}", exc_info=True)
            db_conn.rollback()
            return {
                "statusCode": 500,
                "body": json.dumps({"error": "Database error during initial save."})
            }
        finally:
            db_conn.close()
        
        # Step 4: Evaluate metrics
        try:
            scores, net_score, latencies = evaluate_metrics(rid, category, ctx)
            logger.info(f"[{request_id}] Rating complete: net_score={net_score:.3f}")
        except Exception as e:
            logger.error(f"[{request_id}] Metric evaluation failed: {e}", exc_info=True)
            # Clean up temporary database entry
            try:
                delete_resource(rid)
            except Exception:
                pass
            return {
                "statusCode": 400,
                "body": json.dumps({"error": f"Metric evaluation failed: {str(e)}"})
            }
        
        # Step 5: Check threshold BEFORE uploading to S3
        if not check_ingest_threshold(scores, ctx):
            logger.warning(f"[{request_id}] Rating too low (net={net_score:.3f}), rejecting upload for {canonical_key}")
            # Clean up temporary database entry
            try:
                delete_resource(rid)
            except Exception:
                pass
            return {
                "statusCode": 424,
                "body": json.dumps({
                    "error": "Artifact rating below threshold - not uploaded to S3",
                    "net_score": round(net_score, 3),
                    "metrics": {k: round(v, 3) for k, v in scores.items()},
                    "threshold": 0.5
                })
            }
        
        logger.info(f"[{request_id}] Rating passed (net={net_score:.3f})! Proceeding with S3 upload...")
        
        # Step 6: Upload to S3 (only if rating passed)
        try:
            download_metadata = download_to_s3_streaming(url, S3_BUCKET_NAME, s3_prefix)
            logger.info(f"[{request_id}] Successfully uploaded artifact to s3://{S3_BUCKET_NAME}/{s3_prefix}")
        except Exception as e:
            logger.error(f"[{request_id}] Failed to download artifact: {e}", exc_info=True)
            # Clean up database entry since upload failed
            try:
                delete_resource(rid)
            except Exception:
                pass
            return {
                "statusCode": 500,
                "body": json.dumps({"error": f"Failed to process artifact: {str(e)}"})
            }
        
        # Step 7: Update database with S3 information
        db_conn = open_db()
        try:
            # Extract and flatten download_metadata
            content_size_bytes = download_metadata.get("content_size_bytes", 0)
            file_count = download_metadata.get("file_count", 0)
            is_github = download_metadata.get("is_github", False)
            is_huggingface = download_metadata.get("is_huggingface", False)
            uploaded_keys = download_metadata.get("uploaded_keys", [])
            
            # Prepare ZIP tracking fields
            zip_key = f"downloads/artifact-{rid}.zip"
            
            base_dict = {
                "url": url,
                "s3_bucket": S3_BUCKET_NAME,
                "s3_prefix": s3_prefix,
                "category": category,
                "name": name,
                "version": version,
                "content_size_bytes": content_size_bytes,
                "file_count": file_count,
                "is_github": is_github,
                "is_huggingface": is_huggingface,
                "uploaded_keys": uploaded_keys,  # Keep as array for S3 cleanup
                "pending_upload": False,  # Upload complete
                "zip_key": zip_key,
                "zip_status": "pending"  # ZIP will be created asynchronously
            }
            
            upsert_resource(
                db_conn,
                category=category,
                canonical_key=canonical_key,
                base=base_dict,
                files=getattr(ctx, 'files', [])
            )
            db_conn.commit()
            logger.info(f"[{request_id}] Updated resource {rid} with S3 information")
            
            # Trigger ZIP creation Lambda asynchronously
            try:
                zip_lambda_name = os.environ.get('ZIP_LAMBDA_NAME', f"{os.environ.get('AWS_STACK_NAME', 'ece461-pr-32')}-ArtifactZipFunction")
                logger.info(f"[{request_id}] Triggering ZIP creation Lambda: {zip_lambda_name}")
                
                lambda_client.invoke(
                    FunctionName=zip_lambda_name,
                    InvocationType='Event',  # Asynchronous invocation
                    Payload=json.dumps({
                        'resource_id': rid,
                        's3_bucket': S3_BUCKET_NAME,
                        's3_prefix': s3_prefix,
                        'zip_key': zip_key
                    })
                )
                logger.info(f"[{request_id}] ZIP Lambda invoked successfully")
            except Exception as e:
                logger.error(f"[{request_id}] Failed to invoke ZIP Lambda: {e}", exc_info=True)
                # Don't fail the upload if ZIP creation trigger fails
                
        except Exception as e:
            logger.error(f"[{request_id}] Database error updating S3 info: {e}", exc_info=True)
            db_conn.rollback()
            # Clean up S3 since we couldn't save the reference
            cleanup_s3_artifact(S3_BUCKET_NAME, s3_prefix, uploaded_keys)
            return {
                "statusCode": 500,
                "body": json.dumps({"error": "Database error saving S3 metadata."})
            }
        finally:
            db_conn.close()
        
        # Generate pre-signed URL for download (even though ZIP may not exist yet)
        s3_client = boto3.client('s3')
        download_url = s3_client.generate_presigned_url(
            'get_object',
            Params={'Bucket': S3_BUCKET_NAME, 'Key': zip_key},
            ExpiresIn=3600  # 1 hour
        )
        
        elapsed = time.time() - start_time
        return {
            "statusCode": 201,
            "body": json.dumps({
                "metadata": {
                    "name": name,
                    "id": str(rid),
                    "type": category.lower()
                },
                "data": {
                    "url": url,
                    "download_url": download_url
                }
            })
        }
        
    except Exception as e:
        logger.error(f"[{request_id}] Unexpected error: {e}\n{traceback.format_exc()}")
        return {
            "statusCode": 500,
            "body": json.dumps({"error": f"Internal server error: {str(e)}"})
        }
